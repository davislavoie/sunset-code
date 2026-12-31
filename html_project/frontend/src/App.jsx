import { lazy, Suspense, useEffect, useState } from "react";
import { Link, NavLink, Navigate, Route, Routes, useLocation, useNavigate, useParams, useSearchParams } from "react-router";
import {
  Archive as ArchiveIcon, BookOpen, Menu, CalendarDays, Camera, ChartScatter, ListOrdered, LogIn, Moon, PanelLeftClose, PanelLeftOpen,
  Settings, SlidersHorizontal, Sun, Sunset, Trophy,
} from "lucide-react";
import Tip from "./Tip.jsx";
import { cameraName, fetchCameraData, getJson } from "./api.js";
import Dropdown from "./Dropdown.jsx";
import Calendar from "./pages/Calendar.jsx";
import Archive from "./pages/Archive.jsx";
import Config from "./pages/Config.jsx";
import HsvTuner, { INITIAL_TUNER, loadGalleryCanvas } from "./pages/HsvTuner.jsx";
import MyRanking from "./pages/MyRanking.jsx";
import Ranking from "./pages/Ranking.jsx";
import RankingExplained from "./pages/RankingExplained.jsx";
import { PageSkeleton } from "./Skeleton.jsx";

// Chart pages (bklit/visx, Leaflet) only download when opened.
const ScoreTracker = lazy(() => import("./pages/ScoreTracker.jsx"));

const DEFAULT_CAMERA = "btv_echo_cam";
const MOBILE_BREAKPOINT = 768;
const isMobile = () => window.innerWidth <= MOBILE_BREAKPOINT;

const PUBLIC_PAGES = [
  ["/calendar", "Sunset calendar", CalendarDays],
  ["/ranking", "Ranked images", Trophy],
  ["/score-tracker", "Score tracker", ChartScatter],
  ["/ranking-explained", "Ranking explained", BookOpen],
  ["/cameras", "Cameras", Camera],
];
// Everything that writes lives under /admin so a reverse proxy can gate it.
const ADMIN_PAGES = [
  ["/admin/my-ranking", "My ranking", ListOrdered],
  ["/admin/hsv-tuner", "HSV tuner", SlidersHorizontal],
  ["/admin/config", "Config", Settings],
  ["/admin/archive", "Archive", ArchiveIcon],
];

export default function App() {
  const navigate = useNavigate();
  const { pathname } = useLocation();
  const section = pathname.split("/")[1];
  // A new page opens at its top (e.g. Open day from far down Ranked images), not at the old page's scroll position.
  // Braces matter: newer browsers return a promise from scrollTo, and React calls whatever an effect returns as its cleanup.
  useEffect(() => {
    window.scrollTo({ top: 0, behavior: "instant" });
  }, [pathname]);
  const [searchParams, setSearchParams] = useSearchParams();
  const [cameras, setCameras] = useState([]);
  const [camera, setCamera] = useState(null);
  const [data, setData] = useState(null);
  const [dataCamera, setDataCamera] = useState(null);
  const [error, setError] = useState(null);
  const [tuner, setTuner] = useState(INITIAL_TUNER);
  // Logged in as admin (the browser has the admin password): shows admin-only buttons like Load to HSV Tuner.
  const [isAdmin, setIsAdmin] = useState(false);
  useEffect(() => {
    getJson("/api/admin/status").then((s) => setIsAdmin(!!s.admin)).catch(() => {});
  }, []);
  // Only the explicit buttons collapse it; starts collapsed on mobile.
  const [collapsed, setCollapsed] = useState(isMobile);
  const collapseOnMobile = () => isMobile() && setCollapsed(true);

  useEffect(() => {
    getJson("/api/cameras")
      .then((list) => {
        setCameras(list);
        setCamera(list.includes(DEFAULT_CAMERA) ? DEFAULT_CAMERA : list[0] || DEFAULT_CAMERA);
      })
      .catch((e) => setError(e.message));
  }, []);

  // Keep showing the previous camera's page (dimmed) until the new data arrives.
  useEffect(() => {
    if (!camera) return;
    let live = true;
    setError(null);
    fetchCameraData(camera)
      .then((d) => {
        if (!live) return;
        setData(d);
        setDataCamera(camera);
      })
      .catch((e) => live && setError(e.message));
    return () => {
      live = false;
    };
  }, [camera]);
  const switching = data && camera !== dataCamera && !error;

  // A shared link can name its camera (?camera=..., from /sunset/<camera>/<date>);
  // select it in the sidebar once the camera list has loaded.
  const urlCamera = searchParams.get("camera");
  useEffect(() => {
    if (urlCamera && cameras.includes(urlCamera)) setCamera(urlCamera);
  }, [urlCamera, cameras]);

  function changeCamera(cam) {
    setCamera(cam);
    if (urlCamera || section === "calendar") {
      // Drop the linked camera (it would switch straight back) and, on the calendar, the
      // date, so the new camera opens on its own latest sunset.
      setSearchParams((p) => {
        p.delete("camera");
        if (section === "calendar") {
          p.delete("date");
          p.delete("open");
        }
        return p;
      });
    }
  }

  /** Adds a gallery image to the HSV tuner, then (by default) opens the tuner. */
  async function loadToHsv(url, { navigate: go = true } = {}) {
    const canvas = await loadGalleryCanvas(url);
    // Not crypto.randomUUID(): browsers only have it on https or localhost, and the dashboard is opened over
    // plain http (Tailscale IP), where it threw inside the state update and blanked the whole app.
    const id = `${Date.now()}-${Math.random()}`;
    setTuner((t) => ({ ...t, loaded: [...t.loaded, { id, url, canvas }] }));
    if (go) navigate("/admin/hsv-tuner");
  }

  // Pages that need the selected camera's data show a page-shaped skeleton until it arrives.
  const withData = (render, kind) => (data ? render(data) : !error && <PageSkeleton kind={kind} />);

  // Collapsed, the sidebar is a rail of icons; the name shows as a tooltip instead.
  const railTip = (label) => ({ label: collapsed && label, side: "right" });
  const navLink = ([to, label, Icon]) => (
    <Tip key={to} {...railTip(label)}>
      <NavLink className="nav-btn" to={to} aria-label={label} onClick={collapseOnMobile}>
        <Icon size={16} />
        <span className="nav-label">{label}</span>
      </NavLink>
    </Tip>
  );

  return (
    <div className={`layout${collapsed ? " sidebar-collapsed" : ""}`}>
      <aside className="sidebar">
        <div className="sidebar-inner">
          <div className="sidebar-header">
            <span className="brand-tile">
              <Sunset size={18} />
            </span>
            <h2>Sunsets</h2>
          </div>

          {/* Phones pick the camera in the top bar instead. */}
          <h3 className="hide-mobile">Camera</h3>
          <Dropdown
            className="dd-block sidebar-camera"
            label="Camera"
            placeholder="Loading cameras…"
            options={cameras.map((c) => ({ value: c, label: cameraName(c) }))}
            value={camera}
            onChange={(cam) => {
              changeCamera(cam);
              collapseOnMobile();
            }}
          />

          <hr />
          {PUBLIC_PAGES.map(navLink)}

          {/* Admin pages only show once logged in; the button asks for the password (the browser's own box). */}
          {isAdmin && (
            <>
              <h3>Admin</h3>
              {ADMIN_PAGES.map(navLink)}
            </>
          )}

          <ThemeToggle tip={railTip} />
          {!isAdmin && (
            <Tip {...railTip("Admin log in")}>
              <button className="nav-btn login-btn" aria-label="Admin log in" onClick={() => adminLogin().then((ok) => ok && setIsAdmin(true))}>
                <LogIn size={16} />
                <span className="nav-label">Admin log in</span>
              </button>
            </Tip>
          )}
          <Tip {...railTip("Expand sidebar")}>
            <button className="nav-btn collapse-btn" aria-expanded={!collapsed} aria-label={collapsed ? "Expand sidebar" : "Collapse sidebar"}
              onClick={() => setCollapsed(!collapsed)}>
              {collapsed ? <PanelLeftOpen size={16} /> : <PanelLeftClose size={16} />}
              <span className="nav-label">Collapse</span>
            </button>
          </Tip>
        </div>
      </aside>

      {/* Phones: the open sidebar covers the page and the tabs; a tap beside it closes it (CSS shows this only there). */}
      <div className="sidebar-backdrop" aria-hidden="true" onClick={() => setCollapsed(true)} />

      {/* Phones only: the sidebar slides off screen there, so this floating button brings it back. */}
      <Tip label="Expand sidebar" side="right">
        <button
          className="icon-btn expand-btn"
          aria-label="Expand sidebar"
          hidden={!collapsed}
          onClick={() => setCollapsed(false)}
        >
          <PanelLeftOpen size={18} />
        </button>
      </Tip>

      {/* Phones: camera picker on top, the main pages as tabs at the bottom; More opens the sidebar for the rest. */}
      <header className="mobile-top">
        <span className="brand-tile">
          <Sunset size={16} />
        </span>
        <Dropdown className="mobile-camera" label="Camera" placeholder="Loading…" options={cameras.map((c) => ({ value: c, label: cameraName(c) }))} value={camera} onChange={changeCamera} />
      </header>
      <MobileTabs onMore={() => setCollapsed(false)} />
      {switching && <div className="top-progress" role="progressbar" aria-label="Loading camera" />}

      <main id="content" className={switching ? "is-stale" : undefined} aria-busy={switching || undefined}>
        {error && <div className="status-error">Couldn't load camera data: {error}</div>}
        {/* Re-keyed per section, so pages fade in on navigation but stepping
            between days or views inside the calendar swaps in place. */}
        <div key={section} className="page-enter">
          {section === "admin" && !isAdmin ? (
            <AdminGate onOk={() => setIsAdmin(true)} />
          ) : (
          <Routes>
            <Route path="/" element={<Navigate to="/calendar" replace />} />
            {/* The latest sunset lives in the calendar's Day tab now. /sunset/<camera>/<date>
                stays as the shareable permalink (Flask adds link previews), then opens it here. */}
            <Route path="/sunset/:camera/:date" element={<SunsetPermalink />} />
            <Route
              path="/calendar"
              element={withData((d) => <Calendar data={d} camera={dataCamera} admin={isAdmin} onLoadToHsv={isAdmin ? loadToHsv : undefined} />, "calendar")}
            />
            <Route
              path="/admin/archive"
              element={withData((d) => <Archive data={d} camera={dataCamera} />, "rows")}
            />
            <Route
              path="/ranking"
              element={withData((d) => <Ranking data={d} camera={dataCamera} onLoadToHsv={isAdmin ? loadToHsv : undefined} />, "rows")}
            />
            <Route
              path="/score-tracker"
              element={withData(
                (d) => (
                  <Suspense fallback={<PageSkeleton kind="chart" />}>
                    <ScoreTracker data={d} camera={dataCamera} />
                  </Suspense>
                ),
                "chart",
              )}
            />
            <Route
              path="/admin/hsv-tuner"
              element={withData((d) => (
                <HsvTuner allData={d.all_data} tuner={tuner} setTuner={setTuner} onLoadToHsv={loadToHsv} />
              ))}
            />
            <Route path="/ranking-explained" element={<RankingExplained />} />
            {/* Cameras: the config list (read-only, with a request form) over the map; /admin/config is the same page with editing. */}
            <Route path="/cameras" element={<Config />} />
            <Route
              path="/admin/my-ranking"
              element={withData((d) => <MyRanking data={d} camera={dataCamera} />, "rows")}
            />
            <Route path="/admin/config" element={<Config admin />} />
            {/* Multipliers live in sunset_code/helpers/hsv_score.json now; the old admin editor is gone. */}
            <Route path="*" element={<div className="empty">Page not found.</div>} />
          </Routes>
          )}
        </div>
      </main>
    </div>
  );
}

function SunsetPermalink() {
  const { camera, date } = useParams();
  const params = new URLSearchParams({ view: "day", date, camera });
  return <Navigate to={`/calendar?${params}`} replace />;
}

/** Light / dark switch. Starts from the OS setting; a choice sticks in localStorage. */
function ThemeToggle({ tip }) {
  const systemDark = () => window.matchMedia("(prefers-color-scheme: dark)").matches;
  const [dark, setDark] = useState(() => {
    const chosen = document.documentElement.dataset.theme;
    return chosen ? chosen === "dark" : systemDark();
  });

  function toggle() {
    const next = dark ? "light" : "dark";
    document.documentElement.dataset.theme = next;
    try {
      localStorage.setItem("theme", next);
    } catch {
      // storage blocked: the choice lasts for this visit
    }
    setDark(!dark);
  }

  return (
    <Tip {...tip(dark ? "Light mode" : "Dark mode")}>
      <button className="nav-btn theme-toggle" aria-label={dark ? "Light mode" : "Dark mode"} onClick={toggle}>
        {dark ? <Sun size={16} /> : <Moon size={16} />}
        <span className="nav-label">{dark ? "Light mode" : "Dark mode"}</span>
      </button>
    </Tip>
  );
}

// The 401 from /api/admin/ping makes the browser show its login box; true once the password is right.
const adminLogin = () => fetch("/api/admin/ping").then((r) => r.ok).catch(() => false);

// Admin pages: moving to one inside the app never reaches the server, so ask for the password here.
function AdminGate({ onOk }) {
  const [state, setState] = useState("asking");
  const ask = () => {
    setState("asking");
    adminLogin().then((ok) => (ok ? onOk() : setState("denied")));
  };
  useEffect(ask, []);
  if (state === "asking") return <PageSkeleton />;
  return (
    <div className="empty">
      <p>This page is for the admin.</p>
      <button className="btn" onClick={ask}>Log in</button>
    </div>
  );
}

/** Phones only (CSS hides it elsewhere): Latest and Calendar both live on /calendar, told apart by ?view. */
function MobileTabs({ onMore }) {
  const { pathname, search } = useLocation();
  const view = new URLSearchParams(search).get("view") || "day";
  const onCalendar = pathname === "/calendar";
  const tabs = [
    ["/calendar", "Latest", Sunset, onCalendar && view === "day"],
    ["/calendar?view=month", "Calendar", CalendarDays, onCalendar && view !== "day"],
    ["/ranking", "Best", Trophy, pathname === "/ranking"],
    ["/score-tracker", "Stats", ChartScatter, pathname === "/score-tracker"],
  ];
  return (
    <nav className="mobile-tabs" aria-label="Pages">
      {tabs.map(([to, label, Icon, active]) => (
        <Link key={label} to={to} className={active ? "active" : undefined} aria-current={active ? "page" : undefined}>
          <Icon size={20} />
          <span>{label}</span>
        </Link>
      ))}
      <button type="button" onClick={onMore}>
        <Menu size={20} />
        <span>More</span>
      </button>
    </nav>
  );
}
