const COLORS = ['', '#8b6cff', '#22c3ff', '#2fd08a', '#ffb547', '#ff7a45', '#ef4b5c', '#f06bc4', '#4b5bd6', '#5b6070'];
const REPEAT_AFTER = 450;
const REPEAT_EVERY = 140;
const DRAG_DISTANCE = 12;

const $ = (id) => document.getElementById(id);
const grid = $('grid');
const dialog = $('dialog');

let texts = {};
let icons = {};
let deck = null;
let pageId = null;
let editing = false;
let catalog = null;
let events = null;

/** Builds an element. Text is always set as text, so names can't inject markup. */
function el(tag, props = {}, ...children) {
  const node = document.createElement(tag);
  for (const [key, value] of Object.entries(props)) {
    if (key in node && key !== 'list') node[key] = value;
    else node.setAttribute(key, value);
  }
  node.append(...children.filter((child) => child !== null && child !== undefined));
  return node;
}

/** One of the bundled line icons, or the text itself for emojis. */
function icon(name) {
  const box = el('span', { className: 'icon' });
  if (icons[name]) box.innerHTML = `<svg viewBox="0 0 24 24" aria-hidden="true">${icons[name]}</svg>`;
  else box.textContent = name;
  return box;
}

let toastTimer;
function toast(message) {
  const box = $('toast');
  box.textContent = message;
  box.classList.add('show');
  clearTimeout(toastTimer);
  toastTimer = setTimeout(() => box.classList.remove('show'), 3500);
}

/** Calls the PC. Throws an Error with a message for the user if it fails. */
async function api(path, data) {
  let response;
  try {
    response = await fetch(path, data === undefined ? {} : {
      method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(data),
    });
  } catch {
    throw new Error(texts.offline);
  }
  const answer = await response.json().catch(() => ({}));
  if (response.status === 401) location.reload();
  if (!response.ok) throw new Error(answer.error || texts.failed);
  return answer;
}

async function attempt(action) {
  try {
    return await action();
  } catch (error) {
    toast(error.message);
    return undefined;
  }
}

// ---------- Deck

const currentPage = () => deck.pages.find((page) => page.id === pageId) || deck.pages[0];

/** Rows and columns for the way the device is held. Upright, the grid is turned, the order stays the same. */
function shape() {
  const upright = innerHeight > innerWidth;
  const [short, long] = [deck.rows, deck.columns].sort((a, b) => a - b);
  return upright ? [long, short] : [short, long];
}

function drawTabs() {
  $('tabs').replaceChildren(...(deck.pages.length > 1 || editing ? deck.pages : []).map((page) => {
    const tab = el('button', { textContent: page.name, 'aria-current': String(page.id === currentPage().id) });
    tab.onclick = () => showPage(page.id);
    return tab;
  }));
  if (editing) $('tabs').append(el('button', { textContent: '+', title: texts.new_page, onclick: addPage }));
  $('edit').hidden = !deck.edit;
  $('edit').textContent = editing ? texts.done : texts.edit;
  $('edit').classList.toggle('on', editing);
  $('page-menu').hidden = !editing;
}

function showPage(id) {
  pageId = id;
  try { sessionStorage.setItem('page', id); } catch { /* private mode */ }
  draw();
}

/** Whether a color is so bright that dark text reads better on it. */
function isBright(color) {
  const [r, g, b] = [1, 3, 5].map((at) => parseInt(color.slice(at, at + 2), 16));
  return (r * 299 + g * 587 + b * 114) / 1000 > 145;
}

function draw() {
  if (!deck) return;
  const page = currentPage();
  pageId = page.id;
  drawTabs();
  const [rows, columns] = shape();
  grid.style.setProperty('--rows', rows);
  grid.style.setProperty('--columns', columns);
  grid.classList.toggle('editing', editing);
  grid.replaceChildren(...page.buttons.slice(0, rows * columns).map((button, slot) => key(button, slot)));
  drawStates();
}

function key(button, slot) {
  if (!button) {
    const empty = el('button', { className: 'key empty', textContent: editing ? '+' : '', disabled: !editing,
      'aria-label': editing ? texts.new_button : '' });
    empty.dataset.slot = slot;
    empty.onclick = () => editing && openEditor(slot, null);
    return empty;
  }
  const label = button.label || button.auto_label;
  const node = el('button', { className: 'key', 'aria-label': label }, icon(button.icon || button.auto_icon),
    el('span', { className: 'label', textContent: label }), el('span', { className: 'text', hidden: true }));
  if (button.color) {
    node.classList.add('colored');
    node.classList.toggle('bright', isBright(button.color));
    node.style.setProperty('--tone', button.color);
  }
  node.dataset.slot = slot;
  node.dataset.id = button.id;
  node.oncontextmenu = (event) => event.preventDefault();
  if (editing) drag(node, slot, button);
  else hold(node, button);
  return node;
}

function drawStates() {
  for (const node of grid.querySelectorAll('.key[data-id]')) {
    const state = deck.states[node.dataset.id] || {};
    node.classList.toggle('on', state.on === true);
    node.classList.toggle('missing', state.missing === true);
    if ('on' in state) node.setAttribute('aria-pressed', String(state.on));
    const text = node.querySelector('.text');
    text.textContent = state.text || '';
    text.hidden = !state.text;
  }
}

async function press(node, button) {
  if (button.action.type === 'page') {
    showPage(button.action.page);
    return;
  }
  navigator.vibrate?.(12);
  try {
    await api('/api/press', { id: button.id });
  } catch (error) {
    node.classList.remove('failed');
    void node.offsetWidth;
    node.classList.add('failed');
    toast(error.message);
  }
}

/** Presses the button when it's touched. Buttons like volume repeat while they're held. */
function hold(node, button) {
  let timer;
  const stop = () => { clearTimeout(timer); node.classList.remove('pressed'); };
  node.onpointerdown = (event) => {
    if (event.button) return;
    node.classList.add('pressed');
    press(node, button);
    if (!button.repeat) return;
    const again = async () => {
      await press(node, button);
      if (node.classList.contains('pressed')) timer = setTimeout(again, REPEAT_EVERY);
    };
    timer = setTimeout(again, REPEAT_AFTER);
  };
  node.onpointerup = node.onpointercancel = node.onpointerleave = stop;
  // The keyboard and screen readers send a click without a pointer.
  node.onclick = (event) => { if (event.detail === 0) press(node, button); };
}

/** While editing, a tap opens the editor and dragging swaps two places. */
function drag(node, slot, button) {
  let start = null;
  let target = null;
  node.onpointerdown = (event) => {
    if (event.button) return;
    start = [event.clientX, event.clientY];
    node.setPointerCapture(event.pointerId);
  };
  node.onpointermove = (event) => {
    if (!start) return;
    const [x, y] = [event.clientX - start[0], event.clientY - start[1]];
    if (!node.classList.contains('dragged') && Math.hypot(x, y) < DRAG_DISTANCE) return;
    node.classList.add('dragged');
    node.style.transform = `translate(${x}px, ${y}px)`;
    target?.classList.remove('target');
    target = document.elementFromPoint(event.clientX, event.clientY)?.closest('.key');
    if (target === node) target = null;
    target?.classList.add('target');
  };
  node.onpointerup = () => {
    if (!start) return;
    const dragged = node.classList.contains('dragged');
    const to = target;
    reset();
    if (!dragged) openEditor(slot, button);
    else if (to) attempt(() => api('/api/swap', { page: pageId, from: slot, to: Number(to.dataset.slot) }));
  };
  const reset = node.onpointercancel = () => {
    start = null;
    target?.classList.remove('target');
    target = null;
    node.classList.remove('dragged');
    node.style.transform = '';
  };
  node.onclick = (event) => { if (event.detail === 0) openEditor(slot, button); };
}

// ---------- Editing

function openDialog(title, ...content) {
  dialog.replaceChildren(el('h2', { textContent: title }), ...content);
  dialog.showModal();
}

function field(label, input) {
  return el('label', { textContent: label }, input);
}

/** Asks for a text in a small dialog, e.g. the name of a page. */
function askText(title, label, value, save, extra) {
  const input = el('input', { value, maxLength: 40, required: true });
  const form = el('form', { method: 'dialog' }, field(label, input), el('div', { className: 'row' },
    el('button', { type: 'button', textContent: texts.cancel, onclick: () => dialog.close() }), extra,
    el('button', { className: 'primary', textContent: texts.save })));
  form.onsubmit = async (event) => {
    event.preventDefault();
    if (await attempt(() => save(input.value))) dialog.close();
  };
  openDialog(title, form);
  input.focus();
}

function addPage() {
  askText(texts.new_page, texts.page_name, '', async (name) => {
    const page = await api('/api/page/add', { name });
    pageId = page.id;
    return page;
  });
}

function editPage() {
  const page = currentPage();
  const remove = deck.pages.length > 1 ? el('button', { type: 'button', className: 'danger', textContent: texts.delete_page,
    onclick: async () => {
      if (!confirm(texts.delete_page_question)) return;
      if (await attempt(() => api('/api/page/delete', { page: page.id }))) dialog.close();
    } }) : null;
  askText(texts.rename_page, texts.page_name, page.name, (name) => api('/api/page/rename', { page: page.id, name }), remove);
}

/** A list with search for choosing a scene, a sound or a program. */
function chooser(type, item, action, onPick) {
  const list = el('div', { className: 'list' }, el('p', { textContent: texts.loading }));
  const search = el('input', { type: 'search', placeholder: texts.search, hidden: true });
  const box = el('div', { className: 'chooser' }, search, list);
  box.style.cssText = 'display:grid;gap:6px';
  const load = item.kind === 'page'
    ? Promise.resolve(deck.pages.map((page) => ({ value: page.id, text: page.name })))
    : api(`/api/choices?type=${encodeURIComponent(type)}&field=${encodeURIComponent(item.name)}`);
  load.then((choices) => {
    // The program may not be running, the saved choice should still be there.
    if (action[item.name] && !choices.some((choice) => choice.value === action[item.name])) {
      choices.unshift({ value: action[item.name], text: action.title || action[item.name] });
    }
    search.hidden = choices.length < 9;
    const show = () => {
      const wanted = search.value.trim().toLowerCase();
      const found = choices.filter((c) => `${c.text} ${c.group || ''}`.toLowerCase().includes(wanted)).slice(0, 300);
      let group = '';
      list.replaceChildren(...found.flatMap((choice) => {
        const row = el('button', { type: 'button', textContent: choice.text,
          'aria-pressed': String(choice.value === action[item.name]) });
        row.onclick = () => { onPick(choice); show(); };
        const head = (choice.group || '') !== group ? [el('small', { textContent: choice.group || '–' })] : [];
        group = choice.group || '';
        return [...head, row];
      }));
      if (!found.length) list.append(el('p', { textContent: choices.length ? texts.no_match : texts.nothing }));
    };
    search.oninput = show;
    show();
    list.querySelector('[aria-pressed="true"]')?.scrollIntoView({ block: 'nearest' });
  }).catch((error) => list.replaceChildren(el('p', { textContent: error.message })));
  return box;
}

/** Modifier switches and a text field for a shortcut like ctrl+shift+m. */
function shortcut(value, onChange) {
  const modifiers = ['ctrl', 'shift', 'alt', 'altgr', 'meta'];
  const input = el('input', { value, placeholder: 'ctrl+shift+m', autocapitalize: 'none', autocomplete: 'off', spellcheck: false });
  const parts = () => input.value.toLowerCase().split('+').map((part) => part.trim()).filter(Boolean);
  const mods = el('div', { className: 'mods' }, ...modifiers.map((name) => {
    const button = el('button', { type: 'button', textContent: name });
    button.onclick = () => {
      const old = parts();
      const wanted = modifiers.filter((other) => old.includes(other) !== (other === name));
      const key = old.filter((part) => !modifiers.includes(part));
      input.value = [...wanted, ...(key.length ? key : [''])].join('+');
      update();
    };
    return button;
  }));
  const update = () => {
    for (const button of mods.children) button.setAttribute('aria-pressed', String(parts().includes(button.textContent)));
    onChange(input.value);
  };
  input.oninput = update;
  update();
  return el('div', {}, mods, input, el('small', { textContent: texts.keys_hint }));
}

async function openEditor(slot, button) {
  catalog ??= await attempt(() => api('/api/catalog'));
  if (!catalog) return;
  const page = currentPage().id;
  const draft = { label: '', icon: '', color: '', ...button, action: { ...(button?.action || { type: '' }) } };
  const error = el('p', { className: 'error', role: 'alert' });

  const type = el('select', {}, el('option', { value: '', textContent: texts.choose }));
  for (const group of [...new Set(catalog.map((entry) => entry.group))]) {
    type.append(el('optgroup', { label: group }, ...catalog.filter((entry) => entry.group === group)
      .map((entry) => el('option', { value: entry.type, textContent: entry.label }))));
  }
  type.value = draft.action.type;
  const fields = el('div');
  fields.style.cssText = 'display:grid;gap:14px';
  const showFields = () => {
    const entry = catalog.find((candidate) => candidate.type === type.value);
    fields.replaceChildren(...(entry?.fields || []).map((item) => {
      const set = (value) => { draft.action[item.name] = value; };
      if (item.kind === 'choice' || item.kind === 'page') {
        return el('div', {}, el('label', { textContent: item.label }), chooser(entry.type, item, draft.action, (choice) => {
          set(choice.value);
          if (item.title) draft.action.title = choice.text;
        }));
      }
      const value = draft.action[item.name] ?? item.default;
      set(value);
      if (item.kind === 'keys') return el('div', {}, el('label', { textContent: item.label }), shortcut(value, set));
      const input = el('input', { value, inputMode: item.kind === 'url' ? 'url' : 'text', autocapitalize: 'none' });
      input.oninput = () => set(input.value);
      return field(item.label, input);
    }));
  };
  type.onchange = () => { draft.action = { type: type.value }; showFields(); };
  showFields();

  const label = el('input', { value: draft.label, maxLength: 40, placeholder: texts.label_hint });
  const emoji = el('input', { value: icons[draft.icon] ? '' : draft.icon, maxLength: 12, placeholder: '🎉' });
  const picker = el('div', { className: 'picker' }, ...Object.keys(icons).map((name) => {
    const choice = el('button', { type: 'button', title: name, 'aria-label': name }, icon(name));
    choice.onclick = () => { draft.icon = draft.icon === name ? '' : name; emoji.value = ''; mark(); };
    choice.dataset.name = name;
    return choice;
  }));
  emoji.oninput = () => { draft.icon = emoji.value.trim(); mark(); };
  const colors = el('div', { className: 'colors' }, ...COLORS.map((color) => {
    const choice = el('button', { type: 'button', 'aria-label': color || '–' });
    if (color) choice.style.setProperty('--swatch', color);
    choice.onclick = () => { draft.color = color; mark(); };
    choice.dataset.color = color;
    return choice;
  }));
  const mark = () => {
    for (const choice of picker.children) choice.setAttribute('aria-pressed', String(choice.dataset.name === draft.icon));
    for (const choice of colors.children) choice.setAttribute('aria-pressed', String(choice.dataset.color === draft.color));
  };
  mark();

  const remove = button ? el('button', { type: 'button', className: 'danger', textContent: texts.delete, onclick: async () => {
    if (await attempt(() => api('/api/button', { page, slot, button: null }))) dialog.close();
  } }) : null;
  const form = el('form', { method: 'dialog', noValidate: true }, field(texts.action, type), fields, field(texts.label, label),
    el('div', {}, el('label', { textContent: texts.icon }), picker), field(texts.emoji, emoji),
    el('div', {}, el('label', { textContent: texts.color }), colors), error,
    el('div', { className: 'row' }, el('button', { type: 'button', textContent: texts.cancel, onclick: () => dialog.close() }),
      remove, el('button', { className: 'primary', textContent: texts.save })));
  form.onsubmit = async (event) => {
    event.preventDefault();
    try {
      await api('/api/button', { page, slot, button: { id: button?.id, label: label.value, icon: draft.icon, color: draft.color,
        action: draft.action } });
      dialog.close();
    } catch (problem) {
      error.textContent = problem.message;
    }
  };
  openDialog(button ? texts.edit_button : texts.new_button, form);
}

// ---------- Connection

function connect() {
  events?.close();
  events = new EventSource('/api/events');
  events.addEventListener('deck', (event) => {
    deck = JSON.parse(event.data);
    paint(deck.look);
    if (!deck.edit) editing = false;
    $('offline').hidden = true;
    // Redrawing would take a button away from under the finger that drags it.
    if (!grid.querySelector('.dragged')) draw();
  });
  events.addEventListener('states', (event) => {
    if (!deck) return;
    deck.states = JSON.parse(event.data);
    $('offline').hidden = true;
    drawStates();
  });
  events.addEventListener('bye', () => location.reload());
  events.onerror = () => {
    $('offline').hidden = false;
    if (events.readyState !== EventSource.CLOSED) return;
    // The browser gives up after an error answer, e.g. when this device was removed.
    setTimeout(async () => {
      const hello = await fetch('/api/hello').then((response) => response.json()).catch(() => null);
      if (hello && !hello.paired) location.reload();
      else connect();
    }, 3000);
  };
}

function deviceName() {
  const agent = navigator.userAgent;
  const found = [['iPhone', /iPhone/], ['iPad', /iPad/], ['Android', /Android/], ['Steam Deck', /Steam/], ['Windows', /Windows/],
    ['Mac', /Mac OS/], ['Linux', /Linux/]].find(([, pattern]) => pattern.test(agent));
  return found ? found[0] : 'Browser';
}

function showPairing() {
  const error = el('p', { className: 'error', role: 'alert' });
  const pin = el('input', { id: 'pin', inputMode: 'numeric', autocomplete: 'off', maxLength: 6, required: true, 'aria-label': texts.pin });
  const name = el('input', { value: deviceName(), maxLength: 40 });
  const form = el('form', {}, pin, field(texts.name, name), error, el('button', { className: 'primary', textContent: texts.connect_button }));
  form.style.cssText = 'display:grid;gap:14px';
  form.onsubmit = async (event) => {
    event.preventDefault();
    try {
      await api('/api/pair', { pin: pin.value, name: name.value });
      history.replaceState(null, '', '/');
      location.reload();
    } catch (problem) {
      error.textContent = texts[problem.message] || problem.message;
      pin.select();
    }
  };
  $('pair').replaceChildren(el('img', { src: '/icon.png', alt: '' }), el('h1', { textContent: texts.connect }),
    el('p', { textContent: texts.pin_hint }), form);
  $('pair').hidden = false;
  // The QR code brings the PIN behind the #, which browsers don't send anywhere.
  const scanned = location.hash.match(/^#(\d{6})$/);
  if (scanned) {
    pin.value = scanned[1];
    history.replaceState(null, '', '/');
  } else {
    pin.focus();
  }
}

/** Keeps the screen on where the browser allows it. Over plain http most don't. */
async function keepAwake() {
  try {
    await navigator.wakeLock?.request('screen');
  } catch { /* not allowed */ }
}

const lightScheme = matchMedia('(prefers-color-scheme: light)');
let look = null;

/** Uses the theme and accent color that are set on the PC. */
function paint(changed = look) {
  look = changed;
  const theme = look.theme === 'system' ? (lightScheme.matches ? 'light' : 'dark') : look.theme;
  const [main, second] = look.accents[theme];
  document.documentElement.dataset.theme = theme;
  document.documentElement.style.setProperty('--accent', main);
  document.documentElement.style.setProperty('--accent2', second);
}

async function start() {
  let hello;
  try {
    [hello, icons] = await Promise.all(['/api/hello', '/icons.json'].map((path) => fetch(path).then((r) => r.json())));
  } catch {
    setTimeout(start, 3000);
    return;
  }
  texts = hello.texts;
  document.documentElement.lang = hello.language;
  lightScheme.onchange = () => paint();
  paint(hello.look);
  if (!hello.paired) {
    showPairing();
    return;
  }
  try { pageId = sessionStorage.getItem('page'); } catch { /* private mode */ }
  $('offline').textContent = texts.offline;
  $('bar').hidden = grid.hidden = false;
  $('edit').onclick = () => {
    editing = !editing;
    if (editing) toast(texts.move_hint);
    draw();
  };
  $('page-menu').textContent = '…';
  $('page-menu').title = texts.rename_page;
  $('page-menu').onclick = editPage;
  const full = $('fullscreen');
  full.hidden = !document.documentElement.requestFullscreen;
  full.title = texts.fullscreen;
  full.append(el('span', { textContent: '⛶' }));
  full.onclick = () => (document.fullscreenElement ? document.exitFullscreen() : document.documentElement.requestFullscreen());
  addEventListener('resize', draw);
  document.addEventListener('visibilitychange', () => {
    if (document.hidden) return;
    connect();
    keepAwake();
  });
  connect();
  keepAwake();
}

start();
