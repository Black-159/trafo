// Keeps an open page current. It fetches the page again and swaps the sections marked data-live,
// so nobody has to reload to see a signal. A form somebody is filling in is left alone.
(() => {
  const EVERY_MS = 10_000;
  const GIVE_UP_MS = 8_000;
  const note = document.getElementById("live-note");
  const { url, ...texts } = note.dataset; // the texts come from the page, in its language
  const served = new Map(); // what the server sent last, per section
  document.querySelectorAll("[data-live]").forEach((s) => served.set(s.id, s.innerHTML));
  let fetchedAt = Date.now();
  let request = null;

  const say = (text) => {
    if (note.textContent !== text) note.textContent = text;
    note.hidden = !text;
  };

  // Istanbul time, like every other time on the page.
  const clock = (time) =>
    new Date(time).toLocaleTimeString("en-GB", {
      hour: "2-digit",
      minute: "2-digit",
      timeZone: "Europe/Istanbul",
    });

  // A page can stay open for hours. Once the reading is too old, stop showing it as current.
  const checkAge = () => {
    const box = document.querySelector("[data-age]");
    if (!box) return;
    const passed = Date.now() - fetchedAt;
    const isCurrent = Number(box.dataset.age) + passed / 1000 <= Number(box.dataset.limit);
    if (passed >= 0 && isCurrent) return;
    const old = document.createElement("p");
    old.className = "note urgent";
    old.setAttribute("role", "alert");
    old.textContent = texts.old;
    box.replaceWith(old);
  };

  const isTouched = (field) => {
    if (field.type === "checkbox") return field.checked !== field.defaultChecked;
    if (field.tagName !== "SELECT") return field.value !== field.defaultValue;
    const initial = [...field.options].findIndex((option) => option.defaultSelected);
    return field.selectedIndex !== Math.max(0, initial);
  };

  const isInUse = (section) =>
    [...section.querySelectorAll("input, select, textarea")].some(
      (field) => field === document.activeElement || isTouched(field),
    );

  // Returns false if a section had news but somebody is typing in it.
  const swap = (page) => {
    let complete = true;
    document.querySelectorAll("[data-live]").forEach((section) => {
      const next = page.getElementById(section.id);
      if (!next) return;
      const isSame = next.innerHTML === served.get(section.id);
      if (isSame && section.dataset.live !== "always") return;
      if (isInUse(section)) {
        complete = false;
        return;
      }
      served.set(section.id, next.innerHTML);
      section.replaceWith(document.adoptNode(next));
    });
    return complete;
  };

  const refresh = async () => {
    if (document.hidden || request) return;
    request = new AbortController();
    const timeout = setTimeout(() => request.abort(), GIVE_UP_MS);
    try {
      const answer = await fetch(url, { cache: "no-store", signal: request.signal });
      if (!answer.ok) throw new Error(`HTTP ${answer.status}`);
      const page = new DOMParser().parseFromString(await answer.text(), "text/html");
      if (!page.querySelector("[data-live]")) {
        location.replace(url); // signed out meanwhile
        return;
      }
      const complete = swap(page);
      fetchedAt = Date.now();
      // An alarm at the top is easy to miss for somebody who has scrolled down.
      const alarm = document.querySelector("[data-alarm]");
      if (alarm && alarm.getBoundingClientRect().bottom < 0) say(alarm.textContent.trim());
      else if (!complete) say(texts.changed);
      else say("");
    } catch {
      say(texts.offline.replace("{time}", clock(fetchedAt)));
    } finally {
      clearTimeout(timeout);
      request = null;
    }
  };

  const tick = () => {
    checkAge();
    refresh();
  };
  const timer = setInterval(tick, EVERY_MS);
  document.addEventListener("visibilitychange", tick);
  addEventListener("pageshow", (event) => {
    if (event.persisted) location.replace(url);
  });
  addEventListener("submit", () => {
    clearInterval(timer);
    request?.abort();
  });
})();
