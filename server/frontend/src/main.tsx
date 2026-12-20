// Entry point. Routing is deliberately tiny (three pages), so no router
// library is needed:  /  -> public map,  /admin -> admin,  /terms -> terms.
import { StrictMode, useEffect, useState } from "react";
import { createRoot } from "react-dom/client";
import { ServerInfo } from "./api";
import AdminPage from "./admin/AdminPage";
import StickersPage from "./admin/StickersPage";
import { TermsPage } from "./components/Legal";
import "./index.css";
import MapPage, { loadInfo } from "./MapPage";

function App() {
  const [info, setInfo] = useState<ServerInfo | null>(null);
  const refresh = () => loadInfo().then(setInfo).catch(() => {});
  useEffect(() => { refresh(); }, []);
  const path = location.pathname.replace(/\/+$/, "") || "/";
  if (path === "/terms") return <TermsPage />;
  if (path === "/admin/stickers") return <StickersPage />;
  if (path.startsWith("/admin")) return <AdminPage info={info} refreshInfo={refresh} />;
  return <MapPage info={info} />;
}

if ("serviceWorker" in navigator && import.meta.env.PROD) {
  navigator.serviceWorker.register("/sw.js").catch(() => {});
}

createRoot(document.getElementById("root")!).render(
  <StrictMode>
    <App />
  </StrictMode>,
);
