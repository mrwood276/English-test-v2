import { h } from "../../shared/dom.js";
import { icon } from "../../shared/icons.js";
import { qrSvgElement } from "../../shared/qr.js";
import { toast } from "../../shared/ui.js";

/**
 * Classroom Projector / QR Join modal:
 * Shows a huge scannable QR code + giant join code + optional live joined/working counter
 * so students can scan with their phone camera straight off the classroom projector.
 */
export function openProjectorDialog({
  title = "Open exam",
  code,
  joinUrl = null,
  joined = null,
  working = null,
  onRefresh = null,
}) {
  const url = joinUrl ||
    `${globalThis.location.origin}/?code=${encodeURIComponent(code)}`;

  const counterEl = h("div", { class: "projector-live", hidden: true });
  const paintCounts = (j, w) => {
    if (j === null || j === undefined) {
      counterEl.hidden = true;
      return;
    }
    counterEl.hidden = false;
    counterEl.replaceChildren(
      h("span", { class: "pill ok" }, `${j} joined`),
      w !== null && w !== undefined
        ? h("span", { class: "pill plain" }, `${w} working`)
        : null,
    );
  };
  paintCounts(joined, working);

  const copyCodeBtn = h(
    "button",
    { class: "btn small", type: "button" },
    icon("copy"),
    "Copy code",
  );
  copyCodeBtn.addEventListener("click", async () => {
    try {
      await navigator.clipboard.writeText(code);
      toast(`Code ${code} copied.`);
    } catch {
      toast(`Code: ${code}`);
    }
  });

  const copyLinkBtn = h(
    "button",
    { class: "btn small ghost", type: "button" },
    icon("copy"),
    "Copy link",
  );
  copyLinkBtn.addEventListener("click", async () => {
    try {
      await navigator.clipboard.writeText(url);
      toast("Join link copied.");
    } catch {
      toast(url);
    }
  });

  const fsBtn = h(
    "button",
    { class: "btn small ghost", type: "button", id: "projector-fs" },
    icon("expand"),
    "Fullscreen",
  );
  const closeBtn = h(
    "button",
    { class: "btn small ghost", type: "button", id: "projector-close" },
    "Close",
  );

  const qrBox = h(
    "div",
    { class: "projector-qr" },
    qrSvgElement(url, {
      size: 280,
      quietZone: 4,
      label: `QR code to join ${title} with code ${code}`,
    }),
    h("span", { class: "projector-qr-cap" }, "Scan with phone camera"),
  );

  const dlg = h(
    "dialog",
    { class: "dialog projector-dialog", "aria-labelledby": "projector-title" },
    h(
      "div",
      { class: "projector-top" },
      h(
        "div",
        { class: "projector-heading" },
        h("span", { class: "pill ok" }, "Open now"),
        h("h2", { id: "projector-title" }, title),
      ),
      h("div", { class: "row-flex" }, counterEl, fsBtn, closeBtn),
    ),
    h(
      "div",
      { class: "projector-body" },
      qrBox,
      h(
        "div",
        { class: "projector-code-col" },
        h("span", { class: "projector-lbl" }, "Test code"),
        h("div", { class: "projector-code" }, code),
        h("div", { class: "projector-url" }, url),
        h("div", { class: "row-flex" }, copyCodeBtn, copyLinkBtn),
      ),
    ),
  );

  let timer = null;
  if (typeof onRefresh === "function") {
    const tick = async () => {
      try {
        const res = await onRefresh();
        if (res && dlg.isConnected) paintCounts(res.joined, res.working);
      } catch {
        /* ignore transient refresh failures */
      }
    };
    timer = setInterval(tick, 10_000);
  }

  fsBtn.addEventListener("click", async () => {
    try {
      if (document.fullscreenElement) {
        await document.exitFullscreen();
      } else if (dlg.requestFullscreen) {
        await dlg.requestFullscreen();
      }
    } catch {
      /* fullscreen optional */
    }
  });

  const cleanup = () => {
    if (timer) clearInterval(timer);
    if (document.fullscreenElement === dlg) {
      document.exitFullscreen?.().catch(() => {});
    }
    dlg.remove();
  };

  closeBtn.addEventListener("click", () => {
    dlg.close();
  });
  dlg.addEventListener("close", cleanup);

  document.body.append(dlg);
  dlg.showModal();
  closeBtn.focus();
  return dlg;
}
