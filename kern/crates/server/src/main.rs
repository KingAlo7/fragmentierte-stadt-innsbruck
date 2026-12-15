//! stadtsim-server: liefert die App und die Stadtmodelle aus und rechnet Simulationsläufe live.
//!
//!     stadtsim-server [--wurzel <repo>] [--port 8080]
//!
//! GET  /                          App (app/dist)
//! GET  /staedte/<id>/modell/...   Stadtmodell (statische Dateien, wie auf GitHub Pages)
//! GET  /api/staedte               Liste der Städte mit Modell (aus modell.json)
//! GET  /api/status                Version und Schema
//! WS   /api/sim/<id>?seed=1&dt=15  Simulationslauf: sendet nach jedem Schritt die Kennzahlen als JSON;
//!                                 Nachrichten vom Client: "start", "pause", "schritt", "stopp"

use anyhow::Result;
use axum::extract::ws::{Message, WebSocket, WebSocketUpgrade};
use axum::extract::{Path, Query, State};
use axum::response::{IntoResponse, Json};
use axum::routing::get;
use axum::Router;
use serde::Deserialize;
use stadtsim_kern::{Modell, Welt, SCHEMA};
use std::path::PathBuf;
use std::sync::Arc;
use std::time::Duration;
use tower_http::cors::CorsLayer;
use tower_http::services::{ServeDir, ServeFile};

#[derive(Clone)]
struct App {
    wurzel: Arc<PathBuf>,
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
        .nest_service("/staedte", ServeDir::new(wurzel.join("staedte")))
        .fallback_service(ServeDir::new(&dist).fallback(ServeFile::new(dist.join("index.html"))))
        .layer(CorsLayer::permissive())
        .with_state(App { wurzel: Arc::new(wurzel) })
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
