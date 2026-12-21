/* AI 의견충돌 감지기 — 작은 향상들: 검색 제안, 공유, 탐지 중 자동 새로고침 */
(function () {
  "use strict";

  // ---------------------------------------------------------------- search
  var input = document.getElementById("q");
  var suggest = document.getElementById("suggest");
  if (input && suggest) {
    var timer = null;
    var items = [];
    var active = -1;

    function close() {
      suggest.hidden = true;
      suggest.innerHTML = "";
      items = [];
      active = -1;
    }

    function render(list) {
      suggest.innerHTML = "";
      items = list;
      active = -1;
      if (!list.length) { close(); return; }
      list.forEach(function (c) {
        var a = document.createElement("a");
        a.href = "/c/" + encodeURIComponent(c.key);
        var name = document.createElement("span");
        name.textContent = c.name;
        var sub = document.createElement("span");
        sub.className = "sg-sub";
        sub.textContent = c.leaders && c.leaders.length ? c.leaders.slice(0, 2).join(" · ") : "열어 보기";
        a.appendChild(name);
        a.appendChild(sub);
        suggest.appendChild(a);
      });
      suggest.hidden = false;
    }

    function fetchSuggest(q) {
      if (!q || q.length < 1) { close(); return; }
      fetch("/api/categories?limit=6&q=" + encodeURIComponent(q), { headers: { Accept: "application/json" } })
        .then(function (r) { return r.ok ? r.json() : null; })
        .then(function (data) {
          if (!data || !data.categories) { close(); return; }
          if (input.value.trim() !== q) return; // stale response
          render(data.categories);
        })
        .catch(function () { close(); });
    }

    input.addEventListener("input", function () {
      clearTimeout(timer);
      var q = input.value.trim();
      timer = setTimeout(function () { fetchSuggest(q); }, 180);
    });

    input.addEventListener("keydown", function (e) {
      if (suggest.hidden || !items.length) return;
      if (e.key === "ArrowDown") {
        e.preventDefault();
        active = (active + 1) % items.length;
      } else if (e.key === "ArrowUp") {
        e.preventDefault();
        active = (active - 1 + items.length) % items.length;
      } else if (e.key === "Enter") {
        if (active >= 0) {
          e.preventDefault();
          window.location.href = "/c/" + encodeURIComponent(items[active].key);
          return;
        }
      } else if (e.key === "Escape") {
        close();
        return;
      } else {
        return;
      }
      Array.prototype.forEach.call(suggest.children, function (el, i) {
        el.classList.toggle("active", i === active);
      });
    });

    document.addEventListener("click", function (e) {
      if (!suggest.hidden && !suggest.contains(e.target) && e.target !== input) close();
    });
  }

  // ----------------------------------------------------------------- share
  Array.prototype.forEach.call(document.querySelectorAll("[data-share]"), function (btn) {
    btn.addEventListener("click", function () {
      var url = window.location.href;
      var payload = { title: btn.dataset.title || document.title, text: btn.dataset.text || "", url: url };
      var done = function (ok) {
        var old = btn.textContent;
        btn.textContent = ok ? "공유했어요 ✓" : "공유를 취소했어요";
        setTimeout(function () { btn.textContent = old; }, 1800);
      };
      if (navigator.share) {
        navigator.share(payload).then(function () { done(true); }).catch(function (err) {
          if (err && err.name === "AbortError") return;
          copy(url, done);
        });
      } else {
        copy(url, done);
      }
    });
  });

  function copy(text, cb) {
    if (navigator.clipboard && navigator.clipboard.writeText) {
      navigator.clipboard.writeText(text).then(function () {
        var old = document.querySelector("[data-share]").textContent;
        document.querySelector("[data-share]").textContent = "링크를 복사했어요 ✓";
        setTimeout(function () { document.querySelector("[data-share]").textContent = old; }, 1800);
      }).catch(function () { cb(false); });
      return;
    }
    try {
      var ta = document.createElement("textarea");
      ta.value = text;
      ta.style.position = "fixed"; ta.style.opacity = "0";
      document.body.appendChild(ta);
      ta.select();
      document.execCommand("copy");
      document.body.removeChild(ta);
      cb(true);
    } catch (e) { cb(false); }
  }

  // ---------------------------------------------------------- auto refresh
  var refreshEl = document.querySelector("[data-autorefresh]");
  if (refreshEl) {
    var sec = parseInt(refreshEl.getAttribute("data-autorefresh"), 10) || 3;
    setTimeout(function () { window.location.reload(); }, sec * 1000);
  }
})();
