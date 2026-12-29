// File manager themes (Columns and Explorer). Uses the main page functions.
const ICONS = {
  back: "M15 4l-8 8 8 8 1.8-1.8L10.6 12l6.2-6.2z", forward: "M9 4l8 8-8 8-1.8-1.8 6.2-6.2-6.2-6.2z",
  up: "M12 4l8 8-1.8 1.8-4.9-4.9V20h-2.6V8.9l-4.9 4.9L4 12z",
  icons: "M4 4h7v7H4zm9 0h7v7h-7zM4 13h7v7H4zm9 0h7v7h-7z", list: "M4 5h16v2.4H4zm0 5.800h16v2.400H4zm0 5.800h16V19H4z",
  play: "M6 4l15 8-15 8z", columns: "M3 4h5.5v16H3zm6.8 0h4.4v16H9.8zm5.7 0H21v16h-5.500z", chevron: "M9 5l7 7-7 7-1.6-1.6L12.8 12 7.4 6.6z", home: "M12 3l9 8h-2.5v9h-5v-6h-3v6h-5v-9H3z", folder: "M3 5h7l2 2.500h9V19H3z"
};
const icon = name => {
  const box = document.createElement("span");
  box.style.display = "contents";
  box.innerHTML = `<svg viewBox="0 0 24 24" aria-hidden="true"><path d="${ICONS[name]}"/></svg>`;
  return box;
};
const FOLDER_ART = {
  columns: '<svg viewBox="0 0 64 50" aria-hidden="true"><path d="M3 8a4 4 0 014-4h15l6 6h29a4 4 0 014 4v4H3z" fill="#4ea9e0"/><path d="M3 14h58v29a4 4 0 01-4 4H7a4 4 0 01-4-4z" fill="#7cc8f4"/></svg>',
  explorer: '<svg viewBox="0 0 64 50" aria-hidden="true"><path d="M4 7a3 3 0 013-3h17l6 7h27a3 3 0 013 3v8H4z" fill="#e8a80c"/><path d="M4 15h56v29a3 3 0 01-3 3H7a3 3 0 01-3-3z" fill="#ffd45e"/></svg>'
};
const FILE_ART = '<svg viewBox="0 0 48 60" aria-hidden="true" style="width:46%"><path d="M4 2h28l12 12v44H4z" fill="#fff" stroke="#aaa" stroke-width="2"/><path d="M32 2v12h12" fill="#ddd"/><path d="M12 28h24M12 36h24M12 44h16" stroke="#aaa" stroke-width="3"/></svg>';

let view = "icons", sidebarDirs = null, explorerFiles = [], explorerPath = "", columnView = null;
// Columns theme defaults to column view; Explorer only has icons and details
function savedView() {
  let saved = null;
  try { saved = localStorage.getItem("view"); } catch (e) {}
  if (theme === "columns") return ["icons", "details"].includes(saved) ? saved : "columns";
  return saved === "details" ? "details" : "icons";
}

const typeName = f => t(f.kind === "video" ? "Video" : f.kind === "doc" ? "PDF document" : "Image");

// mouse: one click selects, two open; touch and remote open right away
let pointer = "";
addEventListener("pointerdown", e => pointer = e.pointerType, true);
addEventListener("keydown", () => pointer = "", true);
function entry(name, art, info, openIt, kindClass) {
  const b = el("button", {className: "entry " + (kindClass || ""), title: name},
    el("span", {className: "icon"}, art), el("span", {className: "label", textContent: name}),
    ...info.map(t => el("span", {className: "info", textContent: t})));
  b.dataset.name = name.toLowerCase();
  const select = () => {
    b.parentElement.querySelector(".selected")?.classList.remove("selected");
    b.classList.add("selected");
  };
  b.onfocus = select;
  b.onclick = () => { if (pointer === "mouse") { select(); b.focus(); } else openIt(b); };
  b.ondblclick = () => openIt(b);
  return b;
}
function svgArt(markup) {
  const box = el("span"); box.style.display = "contents"; box.innerHTML = markup; return box;
}

async function renderExplorer(path, parts, stillWanted) {
  const root = $("explorer"), isExplorer = theme === "explorer";
  view = savedView();
  columnView = null;
  const name = parts.length ? parts[parts.length - 1] : t("Photo Album");
  let data = null, error = "";
  try {
    data = await list(path);
    if (!sidebarDirs) sidebarDirs = (await list("")).dirs;
  } catch (status) {
    error = t(status === 404 ? "This folder no longer exists." : "Couldn't open it. Check that the server is running on the Mac.");
  }
  if (!stillWanted()) return;
  const dirs = data ? data.dirs : [];
  explorerFiles = data ? data.files : [];
  explorerPath = path;
  const playable = media(explorerFiles);

  const link = (label, to, art) => el("a", {href: hashOf(to), className: to === (parts[0] || "") ? "on" : ""}, art, el("span", {textContent: label}));
  const side = el("nav", {className: "side"},
    isExplorer ? null : el("div", {className: "dots", ariaHidden: "true"}, el("i"), el("i"), el("i")),
    isExplorer ? null : el("p", {textContent: t("Favorites")}),
    link(t(isExplorer ? "Home" : "Photo Album"), "", icon("home")),
    ...(sidebarDirs || []).map(d => link(d.name, d.path, isExplorer ? svgArt(FOLDER_ART.explorer) : icon("folder"))));

  const button = (label, art, onclick, extra = {}) => {
    const b = el("button", {onclick, ...extra}, icon(art));
    b.setAttribute("aria-label", label);
    return b;
  };
  const back = button(t("Back"), "back", () => history.back());
  const forward = button(t("Forward"), "forward", () => history.forward(), {className: "nav-forward"});
  const choices = [["icons", "Icons"], ["details", isExplorer ? "Details" : "List"], ...(isExplorer ? [] : [["columns", "Columns"]])];
  const views = choices.map(([id, label]) => {
    const b = button(t(label), id === "details" ? "list" : id, () => setView(id));
    b.dataset.view = id;
    if (isExplorer) b.append(t(label));
    return b;
  });
  const play = button(t("Slideshow"), "play", () => explorerPlay(play), {disabled: !playable.length && !dirs.length});
  play.append(el("span", {className: "text", textContent: t("Slideshow")}));
  const search = el("input", {type: "search", placeholder: t("Search"), ariaLabel: t("Search this folder")});

  const files = el("div", {className: "files " + view});
  const status = el("div", {className: "status"});
  const heading = el("div", {className: "heading"}, el("span"), el("span", {textContent: t("Name")}),
    el("span", {textContent: t(isExplorer ? "Date" : "Date taken")}), el("span", {textContent: t("Kind")}));
  const main = el("div", {className: "main" + (view === "details" ? " list" : "")});

  if (isExplorer) {
    const address = el("div", {className: "address"}, el("a", {href: "#", textContent: t("Photo Album")}),
      ...parts.map((p, i) => el("a", {href: hashOf(parts.slice(0, i + 1).join("/")), textContent: p})));
    const up = button(t("Up one folder"), "up", () => location.hash = hashOf(parts.slice(0, -1).join("/")), {disabled: !parts.length});
    const tab = el("div", {className: "tab"}, svgArt(FOLDER_ART.explorer), el("span", {textContent: name}));
    main.append(tab, el("div", {className: "tools"}, back, forward, up, address, search),
      el("div", {className: "commands"}, ...views, play), heading, files, status);
  } else {
    main.append(el("div", {className: "tools"}, back, forward, el("h1", {textContent: name}), ...views, play, search),
      heading, files, status);
  }
  for (const b of views) b.setAttribute("aria-pressed", b.dataset.view === view);
  function setView(id) {
    const rebuild = view === "columns" || id === "columns";
    view = id;
    try { localStorage.setItem("view", id); } catch (e) {}
    if (rebuild) return load();
    files.className = "files " + id;
    main.classList.toggle("list", id === "details");
    for (const b of views) b.setAttribute("aria-pressed", b.dataset.view === id);
  }

  // folders first, then files; drawn in chunks
  const all = [...dirs.map(d => ({dir: d, name: d.name})), ...explorerFiles.map(f => ({file: f, name: f.name}))];
  let wanted = all, drawn = 0;
  function draw() {
    const next = wanted.slice(drawn, drawn + 200).map(item => {
      if (item.dir) return entry(item.name, svgArt(FOLDER_ART[theme]), ["", t("Folder")], () => location.hash = hashOf(item.dir.path));
      const f = item.file;
      const art = f.kind === "doc" ? svgArt(FILE_ART) : el("img", {src: url("thumb", f), alt: "", loading: "lazy"});
      return entry(f.name, art, [f.date ? isoDate(f.date) : "", typeName(f)],
        b => openPlayer(explorerFiles, explorerFiles.indexOf(f), b), f.kind);
    });
    drawn = Math.min(drawn + 200, wanted.length);
    files.append(...next);
  }
  const fill = () => { while (drawn < wanted.length && files.scrollTop + files.clientHeight * 3 > files.scrollHeight) draw(); };
  files.addEventListener("scroll", fill, {passive: true});
  files.addEventListener("focusin", () => { if (files.lastElementChild?.getBoundingClientRect().top < innerHeight * 2) draw(); });
  const total = itemCount;
  search.oninput = () => {
    const q = search.value.trim().toLowerCase();
    wanted = all.filter(i => i.name.toLowerCase().includes(q));
    drawn = 0; files.replaceChildren(); files.scrollTop = 0;
    draw(); fill();
    status.textContent = total(wanted.length);
  };
  status.textContent = error || total(all.length);

  if (view === "columns") {
    status.remove(); heading.remove(); files.remove();
    root.replaceChildren(side, main);
    if (error) { main.append(el("p", {className: "status", textContent: error})); return back.focus(); }
    return showColumns(main, parts, {side, search, play, title: main.querySelector("h1")}, stillWanted);
  }
  root.replaceChildren(side, main);
  draw(); fill();
  (files.querySelector(".entry") || back).focus({preventScroll: true});
}

async function explorerPlay(from) {
  const files = media(explorerFiles).length ? media(explorerFiles) : await firstWithMedia(explorerPath).catch(() => null);
  if (files) openPlayer(files, 0, from || document.activeElement, true);
}

// remote arrows: go to the nearest element in that direction
function explorerMove(key) {
  if (columnView && columnView(key)) return;
  const all = [...document.querySelectorAll("#explorer a, #explorer button, #explorer input, #gear")].filter(n => n.offsetParent !== null || n.id === "gear").filter(n => !n.disabled);
  const from = document.activeElement;
  if (!all.includes(from)) return all[0]?.focus();
  const a = from.getBoundingClientRect(), horizontal = key === "ArrowLeft" || key === "ArrowRight";
  const sign = key === "ArrowRight" || key === "ArrowDown" ? 1 : -1;
  let best = null, score = Infinity;
  for (const n of all) {
    if (n === from) continue;
    const b = n.getBoundingClientRect();
    const dx = b.left + b.width / 2 - (a.left + a.width / 2), dy = b.top + b.height / 2 - (a.top + a.height / 2);
    const forward = (horizontal ? dx : dy) * sign, side = Math.abs(horizontal ? dy : dx);
    if (forward <= 4 || (horizontal && side > a.height / 2 + b.height / 2)) continue;
    const s = forward + side * 3;
    if (s < score) { score = s; best = n; }
  }
  if (best) { best.focus({preventScroll: true}); best.scrollIntoView({block: "nearest"}); }
}

/* ---------- column view ---------- */
const byName = (a, b) => a.name.localeCompare(b.name, LOCALE, {numeric: true});
const when = t => new Date(t * 1000).toLocaleString(LOCALE, {day: "numeric", month: "long", year: "numeric", hour: "2-digit", minute: "2-digit"});
const fileSize = n => n >= 1e9 ? `${(n / 1e9).toLocaleString(LOCALE, {maximumFractionDigits: 1})} GB`
  : n >= 1e6 ? `${(n / 1e6).toLocaleString(LOCALE, {maximumFractionDigits: 1})} MB` : `${Math.max(1, Math.round(n / 1e3))} KB`;

async function showColumns(main, parts, ui, stillWanted) {
  const strip = el("div", {className: "columns"}), pathbar = el("div", {className: "pathbar"});
  main.append(strip, pathbar);
  const columns = [];  // {path, data, box, fill, filter}
  let choice = 0;      // discards stale loads

  function addColumn(path, data) {
    const items = [...data.dirs.map(d => ({dir: d, name: d.name})), ...data.files.map(f => ({file: f, name: f.name}))].sort(byName);
    const column = {path, data, items, wanted: items, drawn: 0, box: el("div", {className: "column"})};
    const index = columns.length;
    column.draw = () => {
      const next = column.wanted.slice(column.drawn, column.drawn + 200).map(item => row(item, index));
      column.drawn = Math.min(column.drawn + 200, column.wanted.length);
      column.box.append(...next);
    };
    column.fill = () => { while (column.drawn < column.wanted.length && column.box.scrollTop + column.box.clientHeight * 3 > column.box.scrollHeight) column.draw(); };
    column.box.addEventListener("scroll", column.fill, {passive: true});
    columns.push(column);
    strip.append(column.box);
    column.draw(); column.fill();
    return column;
  }
  function row(item, index) {
    const f = item.file;
    const art = item.dir ? svgArt(FOLDER_ART.columns) : f.kind === "doc" ? svgArt(FILE_ART) : el("img", {src: url("thumb", f), alt: "", loading: "lazy"});
    const b = el("button", {className: "row", title: item.name}, el("span", {className: "mini"}, art),
      el("span", {className: "label", textContent: item.name}), item.dir ? icon("chevron") : null);
    b.item = item; b.column = index;
    b.onclick = () => {
      // remote or narrow screen (no preview pane): open right away
      if (f && (pointer === "" || (pointer !== "mouse" && innerWidth <= 700))) return open(b);
      b.focus();
      choose(b, true).then(() => { if (item.dir && pointer === "") enter(index + 1); });
    };
    b.ondblclick = () => { if (f) open(b); };
    return b;
  }
  const open = b => {
    const list_ = columns[b.column].data.files;
    openPlayer(list_, list_.indexOf(b.item.file), b);
  };

  // header, sidebar, path bar and address follow the current folder
  function sync(path, file, push) {
    const names = path ? path.split("/") : [];
    explorerPath = path;
    explorerFiles = columns.find(c => c.path === path)?.data.files || [];
    ui.title.textContent = names.length ? names[names.length - 1] : t("Photo Album");
    ui.play.disabled = false;
    for (const a of ui.side.querySelectorAll("a")) a.classList.toggle("on", a.getAttribute("href") === hashOf(names[0] || ""));
    pathbar.replaceChildren(el("a", {href: "#"}, svgArt(FOLDER_ART.columns), el("span", {textContent: t("Photo Album")})),
      ...names.map((n, i) => el("a", {href: hashOf(names.slice(0, i + 1).join("/"))}, svgArt(FOLDER_ART.columns), el("span", {textContent: n}))),
      ...(file ? [el("span", {}, svgArt(FILE_ART), el("span", {textContent: file.name}))] : []));
    const address = location.pathname + location.search + (path ? hashOf(path) : "");
    if (address !== location.pathname + location.search + location.hash) history[push ? "pushState" : "replaceState"](null, "", address);
  }

  async function choose(b, push) {
    const mine = ++choice, index = b.column, item = b.item;
    for (const c of columns.slice(index)) c.box.querySelector(".selected")?.classList.remove("selected");
    b.classList.add("selected");
    for (const c of columns.splice(index + 1)) c.box.remove();
    strip.querySelector(".preview")?.remove();
    if (item.file) {
      sync(columns[index].path, item.file, push);
      showPreview(b);
    } else {
      sync(item.dir.path, null, push);
      let data;
      try { data = await list(item.dir.path); } catch (status) { return; }
      if (mine !== choice || !stillWanted()) return;
      addColumn(item.dir.path, data);
      explorerFiles = data.files;
    }
    strip.scrollLeft = strip.scrollWidth;
  }

  function showPreview(b) {
    const f = b.item.file;
    const picture = f.kind === "doc" ? svgArt(FILE_ART) : el("img", {src: url(f.kind === "video" ? "thumb" : "view", f), alt: f.name});
    const frameBox = el("button", {className: "picture" + (f.kind === "video" ? " video" : ""), onclick: () => open(b)}, picture);
    frameBox.setAttribute("aria-label", t("Open {name}", {name: f.name}));
    const kindName = el("p", {className: "kind", textContent: typeName(f)});
    const facts = el("dl");
    strip.append(el("div", {className: "preview"}, frameBox, el("h2", {textContent: f.name}), kindName,
      el("h3", {textContent: t("Information")}), facts));
    fetch(url("api/info", f) + "&details=1").then(r => r.ok ? r.json() : null).then(info => {
      if (!info?.size || !facts.isConnected) return;  // older server still running
      kindName.textContent = `${typeName(f)} – ${fileSize(info.size)}`;
      const rows_ = [[t("Created"), when(info.created)], [t("Modified"), when(info.modified)],
        [t("Date taken"), info.date ? isoDate(info.date) : ""],
        [t("Dimensions"), info.width ? `${info.width}×${info.height}` : ""]];
      facts.replaceChildren(...rows_.filter(r => r[1]).map(([k, v]) =>
        el("div", {}, el("dt", {textContent: k}), el("dd", {textContent: v}))));
    }).catch(() => {});
  }

  const focusRow = b => { b.focus({preventScroll: true}); b.scrollIntoView({block: "nearest", inline: "nearest"}); };
  function enter(index) {
    const first = columns[index]?.box.querySelector(".row");
    if (first) { focusRow(first); choose(first, false); }
  }

  // arrows: up and down change item, left and right change column
  columnView = key => {
    const b = document.activeElement;
    if (!b.classList.contains("row") || !strip.contains(b)) return false;
    if (key === "ArrowUp" || key === "ArrowDown") {
      const column = columns[b.column];
      if (key === "ArrowDown" && !b.nextElementSibling) column.draw();
      const next = key === "ArrowDown" ? b.nextElementSibling : b.previousElementSibling;
      if (!next) return false;
      focusRow(next); choose(next, false);
      return true;
    }
    if (key === "ArrowRight") {
      if (b.item.dir) b.classList.contains("selected") && columns[b.column + 1] ? enter(b.column + 1)
        : choose(b, false).then(() => enter(b.column + 1));
      return true;
    }
    const parent = columns[b.column - 1]?.box.querySelector(".selected");
    if (!parent) return false;
    focusRow(parent); choose(parent, false);
    return true;
  };

  const path = parts.join("/");
  const paths = ["", ...parts.map((p, i) => parts.slice(0, i + 1).join("/"))];
  let lists;
  try { lists = await Promise.all(paths.map(list)); }
  catch (status) { main.append(el("p", {className: "status", textContent: t("This folder no longer exists.")})); return; }
  if (!stillWanted()) return;
  lists.forEach((data, i) => addColumn(paths[i], data));
  // mark the path to the current folder
  let current = null;
  paths.slice(1).forEach((p, i) => {
    const column = columns[i];
    const at = column.items.findIndex(item => item.dir?.path === p);
    while (column.drawn <= at) column.draw();
    current = column.box.children[at];
    if (current) { current.classList.add("selected"); current.scrollIntoView({block: "nearest"}); }
  });
  sync(path, null, false);
  strip.scrollLeft = strip.scrollWidth;
  ui.search.oninput = () => {
    const column = columns[columns.length - 1], q = ui.search.value.trim().toLowerCase();
    column.wanted = column.items.filter(item => item.name.toLowerCase().includes(q));
    column.drawn = 0; column.box.replaceChildren(); column.box.scrollTop = 0;
    column.draw(); column.fill();
  };
  const start = current || strip.querySelector(".row");
  if (start) start.focus({preventScroll: true});
}
