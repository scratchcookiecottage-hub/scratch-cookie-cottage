(function () {
  const form = document.getElementById("order-form");
  if (!form) return;

  const priceIndividual = parseInt(form.dataset.priceIndividual || "400", 10);
  const priceSixPack = parseInt(form.dataset.priceSixPack || "2200", 10);
  const priceMinisPack = parseInt(form.dataset.priceMinisPack || "1000", 10);
  const minisPerPack = parseInt(form.dataset.minisPerPack || "8", 10);

  const subtotalEl = document.getElementById("subtotal-display");
  const totalEl = document.getElementById("total-display");
  const packSumEl = document.getElementById("pack-sum");
  const packHintEl = document.getElementById("pack-hint");
  const singleSumEl = document.getElementById("single-sum");
  const minisSumEl = document.getElementById("minis-sum");

  // ── Totals ──────────────────────────────────────────────

  function money(cents) {
    return "$" + (cents / 100).toFixed(2);
  }

  function sumInputs(prefix) {
    let total = 0;
    form.querySelectorAll('input[name^="' + prefix + '_"]').forEach(function (input) {
      total += Math.max(0, parseInt(input.value || "0", 10) || 0);
    });
    return total;
  }

  function recalc() {
    const singleTotal = sumInputs("single");
    const packTotal = sumInputs("pack");
    const minisTotal = sumInputs("minis");
    const packs = Math.floor(packTotal / 6);
    const packRemainder = packTotal % 6;

    let subtotal = singleTotal * priceIndividual + packs * priceSixPack + minisTotal * priceMinisPack;

    if (subtotalEl) subtotalEl.textContent = money(subtotal);
    if (totalEl) totalEl.textContent = money(subtotal);

    if (singleSumEl) {
      singleSumEl.textContent =
        singleTotal === 0
          ? "No individual cookies selected"
          : singleTotal + " cookie(s) × " + money(priceIndividual);
    }

    if (minisSumEl) {
      if (minisTotal === 0) {
        minisSumEl.textContent = "No minis packs selected";
      } else {
        var packWord = minisTotal === 1 ? "pack" : "packs";
        minisSumEl.textContent =
          minisTotal +
          " " +
          packWord +
          " · " +
          minisTotal * minisPerPack +
          " minis · " +
          money(minisTotal * priceMinisPack);
      }
    }

    if (packSumEl) {
      packSumEl.textContent = packTotal + " / 6 selected";
    }
    const packStatus = document.getElementById("pack-status");
    if (packStatus) {
      packStatus.classList.remove("ok-box", "warn-box");
      if (packTotal > 0 && packRemainder === 0) {
        packStatus.classList.add("ok-box");
      } else if (packTotal > 0) {
        packStatus.classList.add("warn-box");
      }
    }
    if (packHintEl) {
      if (packTotal === 0) {
        packHintEl.textContent = "Add 6 cookies across flavors for one half-dozen box.";
        packHintEl.className = "pack-hint";
      } else if (packRemainder === 0) {
        packHintEl.textContent =
          packs + " complete 6-pack(s) · " + money(packs * priceSixPack);
        packHintEl.className = "pack-hint ok";
      } else {
        packHintEl.textContent =
          "Need " + (6 - packRemainder) + " more cookie(s) to complete a 6-pack.";
        packHintEl.className = "pack-hint warn";
      }
    }
  }

  form.querySelectorAll('input[type="number"]').forEach(function (el) {
    el.addEventListener("input", recalc);
    el.addEventListener("change", recalc);
  });

  form.querySelectorAll("[data-step]").forEach(function (btn) {
    btn.addEventListener("click", function () {
      const target = form.querySelector("#" + btn.dataset.step);
      if (!target) return;
      const delta = parseInt(btn.dataset.delta || "0", 10);
      const next = Math.max(0, Math.min(100, (parseInt(target.value || "0", 10) || 0) + delta));
      target.value = String(next);
      recalc();
    });
  });

  // ── Market pickup date ──────────────────────────────────

  // Dates are server-rendered radio buttons (locked dates are disabled). The
  // server re-checks the date and the cutoff on submit; this only gives a
  // friendlier message than the browser default.
  const dateLabel = document.getElementById("pickup-selected-label");

  form.addEventListener("submit", function (e) {
    const chosen = form.querySelector('input[name="pickup_date"]:checked');
    if (!chosen) {
      e.preventDefault();
      if (dateLabel) {
        dateLabel.textContent = "Please choose an available market pickup date.";
        dateLabel.className = "pack-status warn-box";
        dateLabel.scrollIntoView({ behavior: "smooth", block: "center" });
      }
    }
  });

  recalc();
})();
