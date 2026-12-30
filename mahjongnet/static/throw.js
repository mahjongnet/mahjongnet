"use strict";
/* The hand that's played with the tools: only the hand is replaced after each throw, so that nothing jumps. Without this it's a new page. */
document.addEventListener("submit", async event => {
  const form = event.target.closest("#trainer form"), {submitter} = event;
  if (!form) return;
  event.preventDefault();
  const trainer = document.getElementById("trainer");
  if (trainer.ariaBusy === "true") return;                           // one throw at a time
  trainer.ariaBusy = "true";
  const asked = new URLSearchParams(new FormData(form)), next = !form.classList.contains("rack");
  if (submitter?.name) asked.set(submitter.name, submitter.value);
  const address = `${location.pathname}?${asked}`;
  try {
    const response = await fetch(address, {signal: Site.timeout(15000)});
    if (!response.ok) throw new Error(response.status);
    const found = new DOMParser().parseFromString(await response.text(), "text/html").getElementById("trainer");
    trainer.replaceWith(found);
    const first = found.querySelector(".rack input[name=n]")?.value, made = found.querySelector(".rack input[name=m]")?.value;
    const kept = new URLSearchParams({level: asked.get("level"), ...(first && {n: first, m: made})});
    history.replaceState(null, "", first ? `${location.pathname}?${kept}` : address);                    // Back leaves the hand, and reloading keeps it
    if (next && found.getBoundingClientRect().top < 0) found.scrollIntoView();
    if (!event.submitter?.matches(":hover")) found.querySelector(".drawn, form button")?.focus({preventScroll: true});
  } catch { location.href = address; }
});
