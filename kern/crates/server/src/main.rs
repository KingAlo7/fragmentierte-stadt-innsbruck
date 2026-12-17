//! stadtsim-server: liefert die App und die Stadtmodelle aus und rechnet Simulationsläufe live.
//!
//!     stadtsim-server [--wurzel <repo>] [--port 8080]
//!
//! GET  /                          App (app/dist)
//! GET  /staedte/<id>/modell/...   Stadtmodell (statische Dateien, wie auf GitHub Pages)
//! GET  /api/staedte               Liste der Städte mit Modell (aus modell.json)
//! GET  /api/status                Version und Schema
//! GET  /api/gebaeude/<id>/<nr>     ein Gebäude mit Haushalten, Personen und Wohnungen (Miete, Rechtsverhältnis; Inspektor)
//! GET  /api/betrieb/<id>/<nr>      ein Betrieb mit seinen Beschäftigten aus dem Gebiet (Inspektor)
//! GET  /api/person/<id>/<nr>       Tagesablauf einer Person: Aktivitäten, Wege, Routen der Autofahrten (Inspektor)
//! WS   /api/sim/<id>?seed=1&dt=15  Simulationslauf: sendet nach jedem Schritt die Kennzahlen als JSON;
//!                                 Nachrichten vom Client: "start", "pause", "schritt", "stopp"

use anyhow::Result;
use axum::extract::ws::{Message, WebSocket, WebSocketUpgrade};
use axum::extract::{Path, Query, State};
use axum::response::{IntoResponse, Json};
use axum::routing::get;
use axum::Router;
use serde::Deserialize;
use stadtsim_kern::tagesablauf::Tagesablaeufe;
use stadtsim_kern::{Haushalt, Modell, Person, Welt, SCHEMA};
use std::collections::HashMap;
use std::path::PathBuf;
use std::sync::{Arc, Mutex};
use std::time::Duration;
use tower_http::cors::CorsLayer;
use tower_http::services::{ServeDir, ServeFile};

#[derive(Clone)]
struct App {
    wurzel: Arc<PathBuf>,
    /// geladene Stadtmodelle mit Index Gebäude -> Haushalte -> Personen (für den Inspektor)
    modelle: Arc<Mutex<HashMap<String, Arc<Bestand>>>>,
    /// Tagesabläufe je Stadt (aus daten/, erst bei Bedarf geladen)
    ablaeufe: Arc<Mutex<HashMap<String, Arc<Tagesablaeufe>>>>,
}

/// Startbestand einer Stadt, nach Gebäude erschlossen.
struct Bestand {
    modell: Modell,
    hh_je_gebaeude: HashMap<i64, Vec<usize>>,
    pers_je_haushalt: HashMap<i64, Vec<usize>>,
    pers_je_betrieb: HashMap<i64, Vec<usize>>,
    hh_gebaeude: HashMap<i64, i64>,
    whg_je_gebaeude: HashMap<i64, Vec<usize>>,
}

impl Bestand {
    fn neu(modell: Modell) -> Bestand {
        let mut hh_je_gebaeude: HashMap<i64, Vec<usize>> = HashMap::new();
        for (i, h) in modell.haushalte.iter().enumerate() {
            hh_je_gebaeude.entry(h.gebaeude).or_default().push(i);
        }
        let mut pers_je_haushalt: HashMap<i64, Vec<usize>> = HashMap::new();
        for (i, p) in modell.personen.iter().enumerate() {
            pers_je_haushalt.entry(p.haushalt).or_default().push(i);
        }
        let mut pers_je_betrieb: HashMap<i64, Vec<usize>> = HashMap::new();
        for (i, p) in modell.personen.iter().enumerate() {
            if p.betrieb >= 0 {
                pers_je_betrieb.entry(p.betrieb).or_default().push(i);
            }
        }
        let hh_gebaeude = modell.haushalte.iter().map(|h| (h.id, h.gebaeude)).collect();
        let mut whg_je_gebaeude: HashMap<i64, Vec<usize>> = HashMap::new();
        for (i, w) in modell.wohnungen.iter().enumerate() {
            whg_je_gebaeude.entry(w.gebaeude).or_default().push(i);
        }
        Bestand { modell, hh_je_gebaeude, pers_je_haushalt, pers_je_betrieb, hh_gebaeude, whg_je_gebaeude }
    }
}

fn arg(name: &str) -> Option<String> {
    let a: Vec<String> = std::env::args().collect();
    a.iter().position(|x| x == name).and_then(|i| a.get(i + 1).cloned())
}

#[tokio::main]
async fn main() -> Result<()> {
    let wurzel = PathBuf::from(arg("--wurzel").unwrap_or_else(|| ".".into())).canonicalize()?;
    let port: u16 = arg("--port").and_then(|p| p.parse().ok()).unwrap_or(8080);
    let app = router(wurzel.clone());
    let lauscher = tokio::net::TcpListener::bind(("127.0.0.1", port)).await?;
    println!("stadtsim-server: http://127.0.0.1:{port}  (Wurzel {})", wurzel.display());
    axum::serve(lauscher, app).await?;
    Ok(())
}

fn router(wurzel: PathBuf) -> Router {
    let dist = wurzel.join("app/dist");
    Router::new()
        .route("/api/status", get(|| async { Json(serde_json::json!({"version": env!("CARGO_PKG_VERSION"), "schema": SCHEMA})) }))
        .route("/api/staedte", get(staedte))
        .route("/api/sim/{id}", get(sim))
        .route("/api/gebaeude/{id}/{nr}", get(gebaeude))
        .route("/api/betrieb/{id}/{nr}", get(betrieb))
        .route("/api/person/{id}/{nr}", get(person))
        .nest_service("/staedte", ServeDir::new(wurzel.join("staedte")))
        .fallback_service(ServeDir::new(&dist).fallback(ServeFile::new(dist.join("index.html"))))
        .layer(CorsLayer::permissive())
        .with_state(App { wurzel: Arc::new(wurzel), modelle: Arc::new(Mutex::new(HashMap::new())), ablaeufe: Arc::new(Mutex::new(HashMap::new())) })
}

/// Alle Städte mit Stadtmodell; dieselbe Liste schreibt die Pipeline für die statische Veröffentlichung (staedte.json).
async fn staedte(State(app): State<App>) -> impl IntoResponse {
    let mut liste = Vec::new();
    if let Ok(rd) = std::fs::read_dir(app.wurzel.join("staedte")) {
        let mut ordner: Vec<_> = rd.flatten().map(|e| e.path()).collect();
        ordner.sort();
        for o in ordner {
            if let Ok(f) = std::fs::File::open(o.join("modell/modell.json")) {
                if let Ok(v) = serde_json::from_reader::<_, serde_json::Value>(f) {
                    liste.push(serde_json::json!({"id": v["id"], "name": v["name"], "land": v["land"], "mitte": v["mitte"]}));
                }
            }
        }
    }
    Json(liste)
}

async fn bestand(app: &App, id: &str) -> Result<Arc<Bestand>, String> {
    if let Some(b) = app.modelle.lock().unwrap().get(id) {
        return Ok(b.clone());
    }
    if id.contains(['/', '\\', '.']) {
        return Err("ungültige Stadt".into());
    }
    let ordner = app.wurzel.join("staedte").join(id).join("modell");
    let b = tokio::task::spawn_blocking(move || Modell::laden(ordner).map(Bestand::neu))
        .await
        .map_err(|e| e.to_string())?
        .map_err(|e| e.to_string())?;
    let b = Arc::new(b);
    app.modelle.lock().unwrap().insert(id.to_string(), b.clone());
    Ok(b)
}

#[derive(serde::Serialize)]
struct HaushaltAntwort<'a> {
    #[serde(flatten)]
    haushalt: &'a Haushalt,
    personen: Vec<&'a Person>,
}

/// Ein Gebäude mit seinen Haushalten und deren Personen.
async fn gebaeude(Path((id, nr)): Path<(String, i64)>, State(app): State<App>) -> impl IntoResponse {
    let b = match bestand(&app, &id).await {
        Ok(b) => b,
        Err(e) => return (axum::http::StatusCode::NOT_FOUND, Json(serde_json::json!({"fehler": e}))).into_response(),
    };
    let m = &b.modell;
    let Some(g) = m.gebaeude.iter().find(|g| g.id == nr) else {
        return (axum::http::StatusCode::NOT_FOUND, Json(serde_json::json!({"fehler": "kein solches Gebäude"}))).into_response();
    };
    let hh: Vec<HaushaltAntwort> = b
        .hh_je_gebaeude
        .get(&nr)
        .map(|v| {
            v.iter()
                .map(|&i| {
                    let h = &m.haushalte[i];
                    let personen = b.pers_je_haushalt.get(&h.id).map(|p| p.iter().map(|&j| &m.personen[j]).collect()).unwrap_or_default();
                    HaushaltAntwort { haushalt: h, personen }
                })
                .collect()
        })
        .unwrap_or_default();
    let whg: Vec<&stadtsim_kern::Wohnung> = b.whg_je_gebaeude.get(&nr).map(|v| v.iter().map(|&i| &m.wohnungen[i]).collect()).unwrap_or_default();
    Json(serde_json::json!({"gebaeude": g, "haushalte": hh, "wohnungen": whg})).into_response()
}

/// Ein Betrieb mit den Personen aus dem Gebiet, die dort arbeiten (Alter, Geschlecht, Wohngebäude).
async fn betrieb(Path((id, nr)): Path<(String, i64)>, State(app): State<App>) -> impl IntoResponse {
    let b = match bestand(&app, &id).await {
        Ok(b) => b,
        Err(e) => return (axum::http::StatusCode::NOT_FOUND, Json(serde_json::json!({"fehler": e}))).into_response(),
    };
    let m = &b.modell;
    let Some(bt) = m.betriebe.iter().find(|x| x.id == nr) else {
        return (axum::http::StatusCode::NOT_FOUND, Json(serde_json::json!({"fehler": "kein solcher Betrieb"}))).into_response();
    };
    let leute: Vec<serde_json::Value> = b
        .pers_je_betrieb
        .get(&nr)
        .map(|v| {
            v.iter()
                .map(|&i| {
                    let p = &m.personen[i];
                    serde_json::json!({"alter": p.alter, "geschlecht": p.geschlecht, "wohngebaeude": b.hh_gebaeude.get(&p.haushalt).copied().unwrap_or(-1)})
                })
                .collect()
        })
        .unwrap_or_default();
    Json(serde_json::json!({"betrieb": bt, "beschaeftigte": leute})).into_response()
}

#[derive(Deserialize)]
struct SimParam {
    seed: Option<u64>,
    dt: Option<u64>,
}

async fn sim(ws: WebSocketUpgrade, Path(id): Path<String>, Query(p): Query<SimParam>, State(app): State<App>) -> impl IntoResponse {
    let ordner = app.wurzel.join("staedte").join(&id).join("modell");
    ws.on_upgrade(move |socket| lauf(socket, ordner, p.seed.unwrap_or(1), p.dt.unwrap_or(15)))
}

async fn lauf(mut socket: WebSocket, ordner: PathBuf, seed: u64, dt: u64) {
    let modell = match tokio::task::spawn_blocking(move || Modell::laden(ordner)).await {
        Ok(Ok(m)) => m,
        Ok(Err(e)) => {
            let _ = socket.send(Message::Text(serde_json::json!({"fehler": e.to_string()}).to_string().into())).await;
            return;
        }
        Err(_) => return,
    };
    let mut welt = Welt::neu(modell, seed);
    let mut laeuft = false;
    let senden = |w: &Welt| Message::Text(serde_json::to_string(&w.kennzahlen()).unwrap().into());
    if socket.send(senden(&welt)).await.is_err() {
        return;
    }
    loop {
        tokio::select! {
            msg = socket.recv() => match msg {
                Some(Ok(Message::Text(t))) => match t.as_str() {
                    "start" => laeuft = true,
                    "pause" => laeuft = false,
                    "schritt" => { welt.schritt(dt); if socket.send(senden(&welt)).await.is_err() { return; } }
                    "stopp" => return,
                    _ => {}
                },
                Some(Ok(_)) => {}
                _ => return,
            },
            _ = tokio::time::sleep(Duration::from_millis(50)), if laeuft => {
                welt.schritt(dt);
                if socket.send(senden(&welt)).await.is_err() { return; }
            }
        }
    }
}

async fn ablaeufe(app: &App, id: &str) -> Result<Arc<Tagesablaeufe>, String> {
    if let Some(t) = app.ablaeufe.lock().unwrap().get(id) {
        return Ok(t.clone());
    }
    if id.contains(['/', '\\', '.']) {
        return Err("ungültige Stadt".into());
    }
    let daten = app.wurzel.join("staedte").join(id).join("daten");
    let t = tokio::task::spawn_blocking(move || Tagesablaeufe::laden(daten)).await.map_err(|e| e.to_string())?.map_err(|e| e.to_string())?;
    let t = Arc::new(t);
    app.ablaeufe.lock().unwrap().insert(id.to_string(), t.clone());
    Ok(t)
}

/// Tagesablauf einer Person mit ihren Merkmalen.
async fn person(Path((id, nr)): Path<(String, i64)>, State(app): State<App>) -> impl IntoResponse {
    let t = match ablaeufe(&app, &id).await {
        Ok(t) => t,
        Err(e) => return (axum::http::StatusCode::NOT_FOUND, Json(serde_json::json!({"fehler": e}))).into_response(),
    };
    let merkmale = bestand(&app, &id).await.ok().and_then(|b| b.modell.personen.iter().find(|p| p.id == nr).cloned());
    match t.person(nr) {
        Some((plan, wege)) => Json(serde_json::json!({"person": merkmale, "plan": plan, "wege": wege})).into_response(),
        None => (axum::http::StatusCode::NOT_FOUND, Json(serde_json::json!({"fehler": "Person ohne Tagesablauf"}))).into_response(),
    }
}
