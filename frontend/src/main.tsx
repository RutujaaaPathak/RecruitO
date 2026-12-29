import React from "react";
import ReactDOM from "react-dom/client";
import { BrowserRouter } from "react-router-dom";
import App from "./App.tsx";
import "./index.css";

// After an update the pages of the old version are gone from the server. An open tab loads the new version, once.
window.addEventListener("vite:preloadError", event => {
  const last = Number(sessionStorage.getItem("recruito-reloaded"));
  if (Date.now() - last < 60_000) return;
  sessionStorage.setItem("recruito-reloaded", String(Date.now()));
  event.preventDefault();
  window.location.reload();
});

ReactDOM.createRoot(document.getElementById("root")!).render(
  <React.StrictMode>
    <BrowserRouter>
      <App />
    </BrowserRouter>
  </React.StrictMode>
);
