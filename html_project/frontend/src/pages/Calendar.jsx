// Sunset Calendar with Day / Week / Month / Year views. The Day tab is the "latest sunset" view:
// the day's best shot and score, then every capture. View, date and the expanded
// day live in the URL so any view can be shared: /calendar?view=month&date=2025-05-16

import { useEffect, useMemo, useRef, useState } from "react";
import { useSearchParams } from "react-router";
import { ChevronLeft, ChevronRight } from "lucide-react";
import { dayPath, thumb as small, useDocumentTitle } from "../api.js";
import DayDetail, { captureName } from "../DayDetail.jsx";
import Dropdown from "../Dropdown.jsx";
import { ForecastCard } from "../Forecast.jsx";
import useMobile from "../useMobile.js";
import TonightCard from "../Tonight.jsx";
import { CALL_TONE, horizonOf } from "../forecast.js";
import Img, { SIZES, sizeForLabel } from "../Img.jsx";
import MinuteChart, { ScoreSparkline } from "../MinuteChart.jsx";
import Reveal from "../Reveal.jsx";
import SunsetHero from "../SunsetHero.jsx";
import Thumbs, { exclusionFor, FlagPill, GlassPill } from "../Thumbs.jsx";
import Tip from "../Tip.jsx";
import { Zoomable } from "../lightbox.jsx";

const VIEWS = [["day", "Day"], ["week", "Week"], ["month", "Month"], ["year", "Year"]];
const WEEKDAYS = ["Sun", "Mon", "Tue", "Wed", "Thu", "Fri", "Sat"];
const MONTH_NAMES = [
  "January", "February", "March", "April", "May", "June",
  "July", "August", "September", "October", "November", "December",
];

function toISODate(d) {
  return `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, "0")}-${String(d.getDate()).padStart(2, "0")}`;
}

function fromISODate(s) {
  const [y, m, d] = s.split("-").map(Number);
  return new Date(y, m - 1, d);
}

function shiftDate(isoStr, { days = 0, months = 0, years = 0 }) {
  const d = fromISODate(isoStr);
  if (months || years) d.setDate(1); // avoid Jan 31 + 1 month landing in March
  d.setFullYear(d.getFullYear() + years, d.getMonth() + months, d.getDate() + days);
  return toISODate(d);
}

const isRealDate = (s) => /^\d{4}-\d{2}-\d{2}$/.test(s) && toISODate(fromISODate(s)) === s;

const isoFor = (year, month, day) =>
  `${year}-${String(month + 1).padStart(2, "0")}-${String(day).padStart(2, "0")}`;

// Captures in the order they were taken (ts is UTC ISO, so it sorts as text). Not by label number: a minute
// frame's best (13_12m_post_best) belongs between the 5 and 15 min after shots, not at the end.
const byTime = (a, b) => (a.ts < b.ts ? -1 : 1);

export default function Calendar({ data, camera, onLoadToHsv, admin = false }) {
  // Shots that don't count (thumbs down, bad view) still show, scored 0% with a pill saying why.
  const { ranked_images: rankedImages, all_data: allData, sunset_data: sunsetData } = data;
  const [params, setParams] = useSearchParams();

  const rankedByDate = useMemo(() => new Map(rankedImages.map((r) => [r.Date, r])), [rankedImages]);
  // One entry per captured day, keyed by "YYYY-MM-DD": the day's best (highest-scoring) shot, or the
  // at-sunset shot when none can be the best (all thumbed down).
  const byDate = useMemo(() => new Map([
    ...sunsetData.map((item) => [item.Date, item]),
    ...rankedImages.map((r) => [r.Date, { ...r, Image: r["Raw Image"] }]),
  ]), [sunsetData, rankedImages]);

  if (!sunsetData.length) {
    return (
      <>
        <h1>Sunset calendar</h1>
        <div className="empty">No data available.</div>
      </>
    );
  }

  // Opens on the latest finished sunset (one with a ranked best shot).
  // A view or date the URL got wrong (a typo, a hand-edited link) falls back to the default instead of an
  // empty page or a rolled-over date (2026-13-45 would show as February 2027).
  const view = VIEWS.some(([key]) => key === params.get("view")) ? params.get("view") : "day";
  const asked = params.get("date");
  const date = (asked && isRealDate(asked) && asked) || [...rankedByDate.keys()].sort().at(-1) || [...byDate.keys()].sort().at(-1);
  const expanded = params.get("open");

  const update = (changes) =>
    setParams((p) => {
      for (const [k, v] of Object.entries(changes)) v == null ? p.delete(k) : p.set(k, v);
      return p;
    });
  const goTo = (newDate) => update({ date: newDate, open: null, mark: null });

  // mark: the day you came from (outlined in orange) after switching from Day to Week, Month or Year, until
  // you move to another week/month/year or pick another day.
  const mark = params.get("mark");
  const viewProps = { date, goTo, byDate, allData, onLoadToHsv, permalinkFor: dayPath, mark };

  return (
    <>
      <h1>Sunset calendar</h1>

      <div className="view-tabs">
        <div className="view-tab-group">
          {VIEWS.map(([key, label]) => (
            <button
              key={key}
              className={`btn view-tab-btn${view === key ? " active" : ""}`}
              onClick={() => update({ view: key, open: null, mark: view === "day" ? date : mark })}
            >
              {label}
            </button>
          ))}
        </div>
        <button className="btn today-btn" onClick={() => goTo(toISODate(new Date()))}>
          Today
        </button>
      </div>

      {view === "day" && <DayView key={date} {...viewProps} camera={camera} admin={admin} best={rankedByDate.get(date)} />}
      {view === "week" && (
        <WeekView {...viewProps} rankedByDate={rankedByDate} openDay={(d) => update({ view: "day", date: d, open: null })} />
      )}
      {view === "year" && <YearView {...viewProps} />}
      {view === "month" && (
        <MonthView
          {...viewProps}
          expanded={expanded}
          setExpanded={(d) => update({ open: d, mark: null })}
        />
      )}
    </>
  );
}

function CalendarHeader({ title, onPrev, onNext, prevDisabled, nextDisabled, prevTitle, nextTitle }) {
  return (
    <div className="calendar-header">
      <Tip label={prevTitle}>
        <button className="btn cal-arrow" aria-label="Previous" disabled={prevDisabled} onClick={onPrev}>
          <ChevronLeft size={18} />
        </button>
      </Tip>
      <div className="calendar-title">{title}</div>
      <Tip label={nextTitle}>
        <button className="btn cal-arrow" aria-label="Next" disabled={nextDisabled} onClick={onNext}>
          <ChevronRight size={18} />
        </button>
      </Tip>
    </div>
  );
}

// ---------------------------------------------------------------------------
// Day view -- the "latest sunset" page: the day's best shot, score and color
// breakdown, then every capture from that day. Arrows jump between captured days.
// ---------------------------------------------------------------------------
function DayView({ date, goTo, allData, camera, admin, best }) {
  const dayImages = allData.filter((img) => img.Date === date).sort(byTime);
  const capturedDays = useMemo(() => [...new Set(allData.map((img) => img.Date))].sort(), [allData]);
  const prev = capturedDays.filter((d) => d < date).at(-1);
  const next = capturedDays.find((d) => d > date);
  const title = fromISODate(date).toLocaleDateString(undefined, {
    weekday: "long", year: "numeric", month: "long", day: "numeric",
  });
  useDocumentTitle(`${camera} sunset · ${title}`);
  // Opens on the day's best shot; picking another (arrows, keys, or a capture below) swaps the hero.
  const heroRef = useRef(null);
  const [selected, setSelected] = useState(null);
  const bestIndex = Math.max(0, dayImages.findIndex((img) => img.Image === best?.["Raw Image"]));
  const shown = selected != null && selected < dayImages.length ? selected : bestIndex;
  const event = dayImages.some((img) => /^\d+_sunrise/.test(img.Label)) ? "sunrise" : "sunset";
  // Phones: the photo arrows already step through every capture, so the list below only shows for admin.
  const mobile = useMobile();

  return (
    <div>
      <CalendarHeader
        title={title}
        onPrev={() => goTo(prev)}
        onNext={() => goTo(next)}
        prevDisabled={!prev}
        nextDisabled={!next}
        prevTitle={prev && `Previous captured day: ${prev}`}
        nextTitle={next && `Next captured day: ${next}`}
      />
      {/* On the latest day: what the sky toward the next sunset looks like. */}
      {!next && <TonightCard camera={camera} />}
      {!dayImages.length ? (
        <div className="empty">No captures for this day.</div>
      ) : (
        <>
          <div ref={heroRef} className="detail-scroll-target">
            <SunsetHero shots={dayImages} index={shown} onSelect={setSelected} best={best} camera={camera} date={date} />
          </div>
          <MinuteChart camera={camera} date={date} dayImages={dayImages} current={dayImages[shown]} onSelect={setSelected} event={event} />
          <ForecastCard date={date} dayImages={dayImages} allData={allData} event={event} />
          {(!mobile || admin) && <div className="detail day-captures">
            <div className="detail-title">
              <h3>All captures</h3>
              <span>{`${dayImages.length} from ${title}`}</span>
              {admin && <ZoomSetting camera={camera} date={date} zoom={dayImages[0].Zoom ?? 0} />}
            </div>
            <div className="day-view-grid">
            {dayImages.map((img, i) => (
              <CaptureCard
                key={img.Image}
                img={img}
                camera={camera}
                admin={admin}
                event={event}
                selected={i === shown}
                onSelect={() => {
                  setSelected(i);
                  heroRef.current?.scrollIntoView({ behavior: "smooth", block: "start" });
                }}
              />
            ))}
            </div>
          </div>}
        </>
      )}
    </div>
  );
}

// Admin: take points off a day the camera was zoomed in (the sky fills the frame, so colors score too high).
const ZOOMS = { "Not zoomed": 0, "Slightly zoomed (−15)": -15, "Zoomed in (−40)": -40 };

function ZoomSetting({ camera, date, zoom }) {
  const [error, setError] = useState(null);
  const save = async (label) => {
    setError(null);
    const res = await fetch("/api/admin/zoom", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ camera, date, zoom: ZOOMS[label] }),
    }).catch((e) => ({ ok: false, statusText: e.message }));
    if (!res.ok) return setError(`Couldn't save: ${res.statusText || res.status}`);
    location.reload(); // every score on the page changes
  };
  return (
    <div className="zoom-setting">
      <Dropdown label="Zoom" options={Object.keys(ZOOMS)} value={Object.keys(ZOOMS).find((k) => ZOOMS[k] === zoom) ?? "Not zoomed"} onChange={save} />
      {error && <span className="error">{error}</span>}
    </div>
  );
}

export function CaptureCard({ img, camera, admin = false, event = "sunset", selected = false, onSelect }) {
  const [thumb, setThumb] = useState(img.Thumb ?? 0);
  const generated = /^(11_|12_)/.test(img.Label);
  const excluded = generated ? null : exclusionFor(img, thumb);
  return (
    <div className={`day-view-card${excluded ? " not-counted" : ""}${selected ? " selected" : ""}`}>
      {onSelect ? (
        <Img src={small(img.Image)} alt={img.Label} loading="lazy" onClick={onSelect} {...sizeForLabel(img.Label)} />
      ) : (
        <Zoomable src={small(img.Image, 960)} full={img.Image} alt={img.Label} loading="lazy" {...sizeForLabel(img.Label)} />
      )}
      <div className="day-view-caption">
        <strong>{captureName(img.Label, event)}</strong>
        <span>
          {img.Time} &middot; Score {Math.round(excluded ? 0 : img["HSV Score"] ?? img.Score)}
          {img.Weather?.temperature_2m != null && <> &middot; {Math.round(img.Weather.temperature_2m)}°F</>}
        </span>
        <FlagPill reason={excluded} />
        <GlassPill glass={img.Glass} hsv={img["HSV Score"]} />
        {admin && !generated && <Thumbs camera={camera} img={img} onChange={(s) => setThumb(s.thumb)} />}
      </div>
    </div>
  );
}

// ---------------------------------------------------------------------------
// Week view -- one card per day, a cut-down Day view: the best shot, its score, the 1 hr
// forecast and the weather. A card opens that day's captures under the week (as in the month view).
// ---------------------------------------------------------------------------
function WeekView({ date, goTo, byDate, rankedByDate, allData, mark, openDay }) {
  const focus = fromISODate(date);
  const weekStart = new Date(focus);
  weekStart.setDate(focus.getDate() - focus.getDay());
  const weekEnd = new Date(weekStart);
  weekEnd.setDate(weekStart.getDate() + 6);

  const today = toISODate(new Date());
  const forecasts = useMemo(
    () => new Map(allData.filter((r) => horizonOf(r.Label) === "02_1h_pre" && r.Forecast).map((r) => [r.Date, r.Forecast])),
    [allData],
  );
  const event = allData.some((img) => /^\d+_sunrise/.test(img.Label)) ? "sunrise" : "sunset";
  // Phones: photo, score and call only; the weather and chart are a tap away in the Day view.
  const mobile = useMobile();

  const days = WEEKDAYS.map((weekday, i) => {
    const dayDate = new Date(weekStart);
    dayDate.setDate(weekStart.getDate() + i);
    const iso = toISODate(dayDate);
    // The day's best shot; before one is picked (today, mid-capture), the sunset shot or the latest capture.
    const shot = rankedByDate.get(iso) ?? byDate.get(iso) ?? allData.filter((img) => img.Date === iso).sort(byTime).at(-1);
    const captures = allData.filter((img) => img.Date === iso);
    return { iso, weekday, day: dayDate.getDate(), shot, captures, image: shot?.["Raw Image"] ?? shot?.Image };
  });

  const fmt = (d) => d.toLocaleDateString(undefined, { month: "short", day: "numeric" });

  return (
    <div>
      <CalendarHeader
        title={`${fmt(weekStart)} – ${fmt(weekEnd)}`}
        onPrev={() => goTo(shiftDate(date, { days: -7 }))}
        onNext={() => goTo(shiftDate(date, { days: 7 }))}
        nextDisabled={days.some((d) => d.iso === today)}
        prevTitle="Previous week"
        nextTitle="Next week"
      />
      <div className="week-grid">
        {days.map(({ iso, weekday, day, shot, captures, image }) => {
          const head = (
            <div className="week-card-head">
              <span>{weekday}</span>
              <strong>{day}</strong>
            </div>
          );
          if (!shot) {
            return (
              <div key={iso} className={`week-card${iso === today ? " today" : ""}`}>
                {head}
                <span className="week-empty">No captures</span>
              </div>
            );
          }
          const w = shot.Weather;
          const call = forecasts.get(iso)?.call;
          const stats = [
            ["Temp", w?.temperature_2m != null && `${Math.round(w.temperature_2m)}°F`],
            ["Cloud", w?.cloud_cover_total != null && `${Math.round(w.cloud_cover_total)}%`],
            ["Wind", (w?.obs_wind_mph ?? w?.wind_speed_10m) != null && `${Math.round(w.obs_wind_mph ?? w.wind_speed_10m)} mph`],
          ].filter(([, v]) => v);
          return (
            <div
              key={iso}
              className={`week-card has-image${iso === today ? " today" : ""}${iso === mark ? " selected" : ""}`}
              role="button"
              tabIndex={0}
              aria-label={`Open ${weekday} ${iso}`}
              onClick={() => openDay(iso)}
              onKeyDown={(e) => {
                if (e.key !== "Enter" && e.key !== " ") return;
                e.preventDefault();
                openDay(iso);
              }}
            >
              {head}
              <div className="week-photo">
                <Img src={small(image)} alt={`${weekday} ${iso}`} loading="lazy" {...SIZES.photo} />
                <FlagPill reason={shot.Excluded} className="on-photo" />
              </div>
              <div className="week-score">{Math.round(shot.Score)}</div>
              <div className="week-meta">{mobile ? shot.Time : `${captureName(shot.Label, event)} · ${shot.Time}`}</div>
              {call && (
                <Tip label="Forecast made 1 hr before">
                  <span className={`bubble ${CALL_TONE[call] ?? ""}`}>{call}</span>
                </Tip>
              )}
              {!mobile && !!stats.length && (
                <dl className="week-stats">
                  {stats.map(([label, value]) => (
                    <div key={label} style={{ display: "contents" }}>
                      <dt>{label}</dt>
                      <dd>{value}</dd>
                    </div>
                  ))}
                </dl>
              )}
              {!mobile && <ScoreSparkline dayImages={captures} event={event} />}
            </div>
          );
        })}
      </div>
    </div>
  );
}

// ---------------------------------------------------------------------------
// Year view -- one row per month, month name on the left, then only the days
// that actually have a capture, laid out left-to-right (missing days and months skipped).
// ---------------------------------------------------------------------------
function YearView({ date, goTo, byDate, allData, onLoadToHsv, permalinkFor, mark }) {
  const year = fromISODate(date).getFullYear();
  const captured = [...byDate.keys()];
  const months = MONTH_NAMES.map((name, m) => [name, m])
    .filter(([, m]) => captured.some((iso) => iso.startsWith(isoFor(year, m, 1).slice(0, 7))));
  // The year is a long page: bring the day you came from into view.
  useEffect(() => {
    document.querySelector(".year-mini-cell.selected")?.scrollIntoView({ block: "center" });
  }, [mark]);

  return (
    <div>
      <CalendarHeader
        title={`${year}`}
        onPrev={() => goTo(shiftDate(date, { years: -1 }))}
        onNext={() => goTo(shiftDate(date, { years: 1 }))}
        nextDisabled={year >= new Date().getFullYear()}
      />
      {/* The year is a very long page: jump straight to a month. */}
      {months.length > 1 && (
        <nav className="year-jump" aria-label="Jump to month">
          {months.map(([name, m]) => (
            <button key={m} className="rank-chip" onClick={() => document.getElementById(`year-month-${m}`)?.scrollIntoView({ block: "start", behavior: "smooth" })}>
              {name.slice(0, 3)}
            </button>
          ))}
        </nav>
      )}
      <div className="year-view-list">
        {!months.length && <div className="empty">No captures this year.</div>}
        {months.map(([name, m]) => (
          <YearMonthRow key={`${year}-${m}`} {...{ year, month: m, name, byDate, allData, onLoadToHsv, permalinkFor, mark }} />
        ))}
      </div>
    </div>
  );
}

function YearMonthRow({ year, month, name, byDate, allData, onLoadToHsv, permalinkFor, mark }) {
  const [openDate, setOpenDate] = useState(null);
  const detailRef = useRef(null);
  // The viewer opens below the whole month, which on a phone is often off-screen: bring it into view.
  useEffect(() => {
    if (openDate) detailRef.current?.scrollIntoView({ block: "start" });
  }, [openDate]);
  const daysInMonth = new Date(year, month + 1, 0).getDate();
  const days = [];
  for (let day = 1; day <= daysInMonth; day++) {
    const iso = isoFor(year, month, day);
    const entry = byDate.get(iso);
    if (entry) days.push({ iso, entry }); // skip days with no captures entirely
  }

  return (
    <>
      <div className="year-month-row" id={`year-month-${month}`}>
        <div className="year-month-row-label">{name}</div>
        <div className="year-month-row-strip">
          {days.map(({ iso, entry }) => (
            <div
              key={iso}
              className={`year-mini-cell has-image${entry.Excluded ? " flagged" : ""}${iso === (openDate ?? mark) ? " selected" : ""}`}
              onClick={() => setOpenDate(iso === openDate ? null : iso)}
            >
              <Tip label={`${iso} · score ${Math.round(entry.Score)}${entry.Excluded ? ` · doesn't count: ${entry.Excluded}` : ""}`}>
                <Img src={small(entry.Image)} alt={iso} loading="lazy" {...SIZES.photo} />
              </Tip>
            </div>
          ))}
        </div>
      </div>
      <div ref={detailRef} className="year-detail-anchor" />
      <Reveal show={!!openDate}>
        {openDate && (
          <DayDetail
            key={openDate}
            date={openDate}
            start={byDate.get(openDate)?.Image}
            allData={allData}
            onClose={() => setOpenDate(null)}
            onLoadToHsv={onLoadToHsv}
            permalink={permalinkFor(openDate)}
          />
        )}
      </Reveal>
    </>
  );
}

/** True when the open day falls in the week (grid row) that ends on `day` of this month. */
function expandedWeek(expanded, year, month, startWeekday, day) {
  if (!expanded) return false;
  const d = fromISODate(expanded);
  if (d.getFullYear() !== year || d.getMonth() !== month) return false;
  const row = (n) => Math.floor((startWeekday + n - 1) / 7);
  return row(d.getDate()) === row(day);
}

// ---------------------------------------------------------------------------
// Month view (the original calendar grid)
// ---------------------------------------------------------------------------
function MonthView({ date, goTo, byDate, allData, onLoadToHsv, permalinkFor, expanded, mark, setExpanded }) {
  const focus = fromISODate(date);
  const year = focus.getFullYear();
  const month = focus.getMonth();

  const now = new Date();
  const isCurrentMonth = year === now.getFullYear() && month === now.getMonth();

  const startWeekday = new Date(year, month, 1).getDay();
  const daysInMonth = new Date(year, month + 1, 0).getDate();
  const trailingBlanks = (7 - ((startWeekday + daysInMonth) % 7)) % 7;

  return (
    <div>
      <CalendarHeader
        title={`${MONTH_NAMES[month]} ${year}`}
        onPrev={() => goTo(shiftDate(date, { months: -1 }))}
        onNext={() => goTo(shiftDate(date, { months: 1 }))}
        nextDisabled={isCurrentMonth}
        prevTitle="Previous month"
        nextTitle="Next month"
      />

      <div>
        <div className="calendar-grid weekday-row">
          {WEEKDAYS.map((wd) => (
            <div key={wd} className="weekday-label">
              {wd}
            </div>
          ))}
        </div>
        <div className="calendar-grid day-grid">
          {Array.from({ length: startWeekday }, (_, i) => (
            <div key={`lead-${i}`} className="calendar-cell empty-cell" />
          ))}
          {Array.from({ length: daysInMonth }, (_, i) => {
            const day = i + 1;
            const iso = isoFor(year, month, day);
            const entry = byDate.get(iso);
            const cell = (
              <div
                key={iso}
                className={`calendar-cell${entry ? " has-image" : ""}${iso === expanded || iso === mark ? " selected" : ""}`}
                onClick={entry ? () => setExpanded(iso === expanded ? null : iso) : undefined}
              >
                <div className="day-number">{day}</div>
                {entry && (
                  <>
                    <Img src={small(entry.Image)} alt={iso} loading="lazy" />
                    <div className="day-time">{entry.Time}</div>
                    <div className="day-score">{Math.round(entry.Score)}</div>
                    <FlagPill reason={entry.Excluded} className="on-photo" />
                  </>
                )}
              </div>
            );
            // The viewer opens inline, right under the week of the day that was clicked (as in the year view).
            const weekEnds = (startWeekday + i) % 7 === 6 || day === daysInMonth;
            if (!weekEnds || !expandedWeek(expanded, year, month, startWeekday, day)) return cell;
            return [cell, ...(day === daysInMonth ? Array.from({ length: trailingBlanks }, (_, t) => (
              <div key={`trail-${t}`} className="calendar-cell empty-cell" />
            )) : []), (
              <div
                key="detail"
                className="cal-inline-detail"
                // Bring the opened day into view (on a phone it opens below the fold and looked like nothing happened).
                ref={(el) => el && el.dataset.for !== expanded && ((el.dataset.for = expanded), requestAnimationFrame(() => el.scrollIntoView({ behavior: "smooth", block: "nearest" })))}
              >
                <DayDetail
                  key={expanded}
                  date={expanded}
                  start={byDate.get(expanded)?.Image}
                  allData={allData}
                  onClose={() => setExpanded(null)}
                  onLoadToHsv={onLoadToHsv}
                  permalink={permalinkFor(expanded)}
                />
              </div>
            )];
          })}
          {!expandedWeek(expanded, year, month, startWeekday, daysInMonth) && Array.from({ length: trailingBlanks }, (_, i) => (
            <div key={`trail-${i}`} className="calendar-cell empty-cell" />
          ))}
        </div>
      </div>

    </div>
  );
}
