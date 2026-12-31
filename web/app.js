// The page itself: opening a file and showing the lists.
// Nothing is saved, so closing or reloading the page clears everything.

import { ExportError, compare, readExport } from "./export.js";

const TABS = ["unreturned", "fans", "skipped"];

const $ = (id) => document.getElementById(id);
const count = (list, one, many) => `${list.length.toLocaleString("en")} ${list.length === 1 ? one : many}`;
const formatDate = (date) => new Date(date).toLocaleDateString("en", { dateStyle: "long", timeZone: "UTC" });
const profile = (name) => `https://www.instagram.com/${name}/`;

const startTitle = $("title").textContent;
let data = null; // The export on screen.
let skipped = new Set();
let opened = new Set(); // People whose profile was opened.
let tab = TABS[0];

// --- Opening a file ----------------------------------------------------------

async function open(file) {
  if (!file || $("choose").disabled) return;
  $("error").hidden = true;
  $("reading").textContent = "Reading your file...";
  $("choose").disabled = true;
  try {
    data = await readExport(file);
    skipped = new Set();
    opened = new Set();
    tab = TABS[0];
    showResults();
  } catch (error) {
    if (!(error instanceof ExportError)) console.error(error);
    $("error").textContent =
      error instanceof ExportError ? error.message : "Something went wrong while reading this file. Try again.";
    $("error").hidden = false;
    if (!$("results").hidden) showStart();
  } finally {
    $("reading").textContent = "";
    $("choose").disabled = false;
    $("file").value = ""; // So that choosing the same file again works.
  }
}

// --- Showing things ----------------------------------------------------------

/** Tell screen readers about a change that everyone else can see. */
function announce(text) {
  $("announce").textContent = text;
}

function showStart() {
  $("start").hidden = false;
  $("results").hidden = true;
  $("back").hidden = !data;
  $("title").textContent = startTitle;
  $("title").focus();
  scrollTo(0, 0);
}

function showResults() {
  $("start").hidden = true;
  $("results").hidden = false;
  $("error").hidden = true;
  render();
  $("title").focus();
  scrollTo(0, 0);
}

function render() {
  const result = compare(data, skipped);
  const { notFollowingBack, notFollowed, mutual } = result;
  const onlyYou = data.following.length - mutual;
  const onlyThem = data.followers.length - mutual;

  if (notFollowingBack.length) {
    $("title").textContent = `${count(notFollowingBack, "person doesn't", "people don't")} follow you back`;
  } else {
    $("title").textContent = onlyYou ? "Everyone else follows you back" : "Everyone you follow follows you back";
  }
  $("source").textContent = [data.account, data.date && `export from ${formatDate(data.date)}`]
    .filter(Boolean)
    .join(", ");

  // Instagram only covers the last year unless you change the date range.
  const yearBefore = data.date && new Date(Date.parse(data.date) - 370 * 86400000).toISOString().slice(0, 10);
  $("range").hidden = !(yearBefore && data.oldest > yearBefore);
  if (!$("range").hidden) {
    $("range").textContent =
      `The earliest follow in this file is from ${formatDate(data.oldest)}. If you've used Instagram for longer, ` +
      `these lists are incomplete. Request a new export with the date range set to "All time".`;
  }

  $("following-label").textContent = `You follow ${data.following.length.toLocaleString("en")}, and ${mutual.toLocaleString("en")} of them follow you back`;
  $("followers-label").textContent = `${count(data.followers, "person follows", "people follow")} you`;
  $("bars").style.gridTemplateColumns = `${onlyYou}fr ${mutual}fr ${onlyThem}fr`;

  const labels = {
    unreturned: `Don't follow you (${notFollowingBack.length})`,
    fans: `You don't follow (${notFollowed.length})`,
    skipped: `Skipped (${skipped.size})`,
  };
  for (const name of TABS) {
    const button = $(`tab-${name}`);
    button.textContent = labels[name];
    button.setAttribute("aria-selected", String(name === tab));
    button.tabIndex = name === tab ? 0 : -1;
  }
  $("panel").setAttribute("aria-labelledby", `tab-${tab}`);
  const panels = {
    unreturned: () => unreturnedPanel(result),
    fans: () => fansPanel(result),
    skipped: skippedPanel,
  };
  $("panel").replaceChildren(...panels[tab]());
  if ($("panel").querySelector(".people")) $("panel").querySelector("p").after(saveButton());
}

function unreturnedPanel({ notFollowingBack }) {
  if (!notFollowingBack.length) return [text("There's nobody to show here.")];
  return [
    text(
      "Open a profile to unfollow them on Instagram. A few at a time is safer, because Instagram can limit accounts " +
        "that unfollow many people quickly. Skip anyone you want to go on following.",
    ),
    people(notFollowingBack, "Skip"),
  ];
}

function fansPanel({ notFollowed }) {
  const following = new Set(data.following);
  const pending = new Set(data.pending);
  const asked = data.followers.filter((name) => pending.has(name) && !following.has(name));
  const panel = [];
  if (asked.length) {
    panel.push(text(`${count(asked, "more person isn't", "more people aren't")} shown, because you've asked to follow them.`));
  }
  panel.push(notFollowed.length ? people(notFollowed, "Skip") : text("There's nobody to show here."));
  return panel;
}

function skippedPanel() {
  if (!skipped.size) return [text("People you skip are listed here and left out of the first two lists.")];
  return [text("These people are left out of the first two lists."), people([...skipped].sort(), "Stop skipping")];
}

function text(content) {
  const paragraph = document.createElement("p");
  paragraph.textContent = content;
  return paragraph;
}

/** A list of profile links, each with a button that skips the person or stops skipping them. */
function people(names, action) {
  const list = document.createElement("ul");
  list.className = "people";
  for (const name of names) {
    const item = document.createElement("li");
    const link = document.createElement("a");
    link.href = profile(name);
    link.target = "_blank";
    link.rel = "noreferrer";
    link.textContent = name;
    const mark = document.createElement("span");
    mark.textContent = opened.has(name) ? "Opened" : "";
    // auxclick covers opening with the middle mouse button.
    for (const event of ["click", "auxclick"]) {
      link.addEventListener(event, ({ button }) => {
        if (button === 2) return;
        opened.add(name);
        mark.textContent = "Opened";
      });
    }
    const button = document.createElement("button");
    button.type = "button";
    button.className = "quiet";
    button.textContent = action;
    button.setAttribute("aria-label", `${action} ${name}`);
    button.addEventListener("click", () => toggleSkip(name));
    item.append(link, mark, button);
    list.append(item);
  }
  return list;
}

function toggleSkip(name) {
  const position = [...$("panel").querySelectorAll("li button")].indexOf(document.activeElement);
  const skip = !skipped.has(name);
  if (skip) skipped.add(name);
  else skipped.delete(name);
  render();
  announce(skip ? `Skipped ${name}` : `No longer skipping ${name}`);
  // The button that was pressed is gone, so move to the one that took its place.
  const buttons = $("panel").querySelectorAll("li button");
  (buttons[Math.min(Math.max(position, 0), buttons.length - 1)] ?? $(`tab-${tab}`)).focus({ preventScroll: true });
}

function saveButton() {
  const button = document.createElement("button");
  button.type = "button";
  button.className = "quiet";
  button.textContent = "Save this list as a text file";
  button.addEventListener("click", saveList);
  return button;
}

function saveList() {
  const lines = [...$("panel").querySelectorAll(".people a")].map((link) => `${link.textContent}  ${link.href}\n`);
  const link = document.createElement("a");
  link.href = URL.createObjectURL(new Blob(lines, { type: "text/plain" }));
  link.download = ["mutuals", data.account, data.date, tab].filter(Boolean).join("-") + ".txt";
  link.click();
  setTimeout(() => URL.revokeObjectURL(link.href), 10000);
}

// --- Start -------------------------------------------------------------------

$("choose").addEventListener("click", () => $("file").click());
$("file").addEventListener("change", () => open($("file").files[0]));
$("back").addEventListener("click", showResults);
$("another").addEventListener("click", showStart);

$("tabs").addEventListener("click", ({ target }) => {
  if (target.role !== "tab") return;
  tab = target.id.replace("tab-", "");
  render();
});
$("tabs").addEventListener("keydown", (event) => {
  const last = TABS.length - 1;
  const at = TABS.indexOf(tab);
  const next = { ArrowRight: at === last ? 0 : at + 1, ArrowLeft: at === 0 ? last : at - 1, Home: 0, End: last }[event.key];
  if (next === undefined) return;
  event.preventDefault();
  tab = TABS[next];
  render();
  $(`tab-${tab}`).focus();
});

// A file dropped anywhere opens here. Otherwise the browser would leave the page.
addEventListener("dragover", (event) => {
  event.preventDefault();
  $("drop").classList.add("over");
});
addEventListener("dragleave", (event) => {
  if (!event.relatedTarget) $("drop").classList.remove("over");
});
addEventListener("drop", (event) => {
  event.preventDefault();
  $("drop").classList.remove("over");
  open(event.dataTransfer.files[0]);
});
