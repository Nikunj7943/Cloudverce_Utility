// Idle sign-out. Copyright (c) 2026, Nikunj Parmar. MIT License.
//
// Signs people out after a period of inactivity set per group (or a site default) in
// Cloudverce Utility. Nothing is shown while someone is working: a small "Still there?"
// card appears only in the last minute or two. All open tabs share one activity clock.
(function () {
	"use strict";

	const LAST_KEY = "cvu_idle_last_activity";
	const OUT_KEY = "cvu_idle_signed_out";
	const KEEPALIVE_MS = 4 * 60 * 1000;
	const ACTIVITY_EVENTS = ["mousedown", "keydown", "wheel", "touchstart", "mousemove"];

	let timeout = 0; // seconds
	let warnAt = 0; // seconds before sign-out when the card appears
	let lastLocal = Date.now();
	let lastWrite = 0;
	let lastKeepalive = Date.now();
	let timer = null;
	let $card = null;
	let warned = false;
	let signingOut = false;
	let audioCtx = null;

	function lastActivity() {
		const shared = parseInt(localStorage.getItem(LAST_KEY) || "0", 10);
		return Math.max(lastLocal, shared || 0);
	}

	function markActive() {
		if (signingOut) return;
		lastLocal = Date.now();
		if (lastLocal - lastWrite > 2000) {
			lastWrite = lastLocal;
			localStorage.setItem(LAST_KEY, String(lastLocal));
		}
		if (!audioCtx) {
			const Ctx = window.AudioContext || window.webkitAudioContext;
			if (Ctx) audioCtx = new Ctx();
		}
	}

	function chime() {
		if (!audioCtx) return;
		try {
			if (audioCtx.state === "suspended") audioCtx.resume();
			const t = audioCtx.currentTime;
			const osc = audioCtx.createOscillator();
			const gain = audioCtx.createGain();
			osc.type = "sine";
			osc.frequency.setValueAtTime(740, t);
			gain.gain.setValueAtTime(0.0001, t);
			gain.gain.exponentialRampToValueAtTime(0.15, t + 0.03);
			gain.gain.exponentialRampToValueAtTime(0.0001, t + 0.5);
			osc.connect(gain).connect(audioCtx.destination);
			osc.start(t);
			osc.stop(t + 0.55);
		} catch (e) {
			/* sound is optional */
		}
	}

	function fmt(secs) {
		secs = Math.max(0, Math.ceil(secs));
		const m = Math.floor(secs / 60);
		const s = String(secs % 60).padStart(2, "0");
		return `${m}:${s}`;
	}

	// ── Card ────────────────────────────────────────────────────────────────

	function showCard(remaining) {
		if (!$card) {
			injectCss();
			$card = $(`
				<div class="cvu-idle" role="alertdialog" aria-live="assertive" aria-labelledby="cvu-idle-title">
					<div class="cvu-idle-title" id="cvu-idle-title">${__("Still there?")}</div>
					<div class="cvu-idle-text">${__("For your security you'll be signed out in")} <b class="cvu-idle-count"></b>.</div>
					<div class="cvu-idle-bar"><span></span></div>
					<div class="cvu-idle-actions">
						<button class="btn btn-default btn-xs" data-act="out">${__("Sign out")}</button>
						<button class="btn btn-primary btn-xs" data-act="stay">${__("Stay signed in")}</button>
					</div>
				</div>`).appendTo(document.body);
			$card.find("[data-act=stay]").on("click", () => {
				markActive();
				localStorage.setItem(LAST_KEY, String(Date.now()));
				keepalive(true);
				hideCard();
			});
			$card.find("[data-act=out]").on("click", () => signOut("manual"));
			requestAnimationFrame(() => $card && $card.addClass("show"));
			$card.find("[data-act=stay]").trigger("focus");
		}
		$card.find(".cvu-idle-count").text(fmt(remaining));
		$card.find(".cvu-idle-bar span").css("width", `${Math.max(0, (remaining / warnAt) * 100)}%`);
	}

	function hideCard() {
		warned = false;
		if (!$card) return;
		const $c = $card;
		$card = null;
		$c.removeClass("show");
		setTimeout(() => $c.remove(), 200);
	}

	// ── Session ─────────────────────────────────────────────────────────────

	function keepalive(force) {
		const now = Date.now();
		if (!force && (now - lastKeepalive < KEEPALIVE_MS || now - lastActivity() > KEEPALIVE_MS)) return;
		lastKeepalive = now;
		frappe.call({
			method: "frappe.auth.get_logged_user",
			freeze: false,
			error: () => {},
			statusCode: { 401: goToLogin, 403: goToLogin },
		});
	}

	function goToLogin() {
		const back = encodeURIComponent(location.pathname + location.search);
		location.href = `/login?redirect-to=${back}`;
	}

	function signOut(reason) {
		if (signingOut) return;
		signingOut = true;
		clearInterval(timer);
		localStorage.setItem(OUT_KEY, String(Date.now()));
		const done = () => goToLogin();
		frappe.call({ method: "logout", callback: done, error: done });
		if (reason === "idle") setTimeout(done, 3000);
	}

	function tick() {
		const remaining = timeout - (Date.now() - lastActivity()) / 1000;
		if (remaining <= 0) {
			signOut("idle");
			return;
		}
		if (remaining <= warnAt) {
			if (!warned) {
				warned = true;
				chime();
			}
			showCard(remaining);
		} else if ($card) {
			hideCard();
		}
		keepalive(false);
	}

	function start() {
		if (timer || !window.frappe || !frappe.boot || !frappe.session) return;
		if (frappe.session.user === "Guest" || location.pathname.startsWith("/login")) return;
		if (frappe.boot.cloudverce_enable_session_timer === 0) return;
		timeout = parseInt(frappe.boot.cloudverce_idle_timeout_seconds || 0, 10);
		if (!(timeout > 0)) return; // no idle sign-out configured for this person

		warnAt = Math.min(120, Math.max(30, Math.floor(timeout / 5)));
		markActive();
		localStorage.setItem(LAST_KEY, String(Date.now()));
		ACTIVITY_EVENTS.forEach((e) => document.addEventListener(e, markActive, { passive: true, capture: true }));
		window.addEventListener("storage", (e) => {
			if (e.key === OUT_KEY && e.newValue && !signingOut) {
				signingOut = true;
				goToLogin();
			}
			if (e.key === LAST_KEY && $card) tick();
		});
		timer = setInterval(tick, 1000);
	}

	function injectCss() {
		if (document.getElementById("cvu-idle-css")) return;
		const s = document.createElement("style");
		s.id = "cvu-idle-css";
		s.textContent = `
			.cvu-idle{position:fixed;right:20px;bottom:20px;z-index:1060;width:300px;background:var(--card-bg,#fff);color:var(--text-color);
				border:1px solid var(--border-color);border-radius:var(--border-radius-lg,12px);box-shadow:var(--shadow-xl,0 12px 32px rgba(0,0,0,.18));
				padding:14px 16px;opacity:0;transform:translateY(8px);transition:opacity .2s,transform .2s}
			.cvu-idle.show{opacity:1;transform:none}
			.cvu-idle-title{font-weight:600;margin-bottom:2px}
			.cvu-idle-text{font-size:var(--text-sm,13px);color:var(--text-muted)}
			.cvu-idle-count{color:var(--text-color);font-variant-numeric:tabular-nums}
			.cvu-idle-bar{height:3px;background:var(--control-bg);border-radius:3px;margin:10px 0;overflow:hidden}
			.cvu-idle-bar span{display:block;height:100%;background:var(--orange-500,#f59e0b);transition:width 1s linear}
			.cvu-idle-actions{display:flex;gap:8px;justify-content:flex-end}
			@media (max-width:480px){.cvu-idle{left:12px;right:12px;width:auto}}
		`;
		document.head.appendChild(s);
	}

	$(document).on("app_ready", start);
	if (window.frappe && frappe.boot && frappe.boot.user) setTimeout(start, 0);
})();
