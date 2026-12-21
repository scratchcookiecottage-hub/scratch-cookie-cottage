(function () {
  const form = document.getElementById("order-form");
  if (!form) return;

  const priceIndividual = parseInt(form.dataset.priceIndividual || "400", 10);
  const priceSixPack = parseInt(form.dataset.priceSixPack || "2200", 10);
  const priceMinisPack = parseInt(form.dataset.priceMinisPack || "1000", 10);
  const minisPerPack = parseInt(form.dataset.minisPerPack || "8", 10);
  const deliveryFee = parseInt(form.dataset.deliveryFee || "0", 10);
  const deliveryMin = parseInt(form.dataset.deliveryMin || "2000", 10);

  const subtotalEl = document.getElementById("subtotal-display");
  const deliveryEl = document.getElementById("delivery-display");
  const totalEl = document.getElementById("total-display");
  const packSumEl = document.getElementById("pack-sum");
  const packHintEl = document.getElementById("pack-hint");
  const singleSumEl = document.getElementById("single-sum");
  const minisSumEl = document.getElementById("minis-sum");

  let allowedZips = [];
  try {
    allowedZips = JSON.parse(form.dataset.allowedZips || "[]");
  } catch (e) {
    allowedZips = [];
  }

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

  function currentSubtotal() {
    const singleTotal = sumInputs("single");
    const packTotal = sumInputs("pack");
    const minisTotal = sumInputs("minis");
    const packs = Math.floor(packTotal / 6);
    return singleTotal * priceIndividual + packs * priceSixPack + minisTotal * priceMinisPack;
  }

  function recalc() {
    const singleTotal = sumInputs("single");
    const packTotal = sumInputs("pack");
    const minisTotal = sumInputs("minis");
    const packs = Math.floor(packTotal / 6);
    const packRemainder = packTotal % 6;

    // Every order is a Sunday delivery order.
    const subtotal = currentSubtotal();
    const fee = deliveryFee;

    if (subtotalEl) subtotalEl.textContent = money(subtotal);
    if (deliveryEl) deliveryEl.textContent = money(fee);
    if (totalEl) totalEl.textContent = money(subtotal + fee);

    const minEl = document.getElementById("delivery-min-feedback");
    if (minEl) {
      if (subtotal > 0 && subtotal < deliveryMin) {
        minEl.textContent =
          "Delivery needs a cookie total of at least " +
          money(deliveryMin) +
          ". Add " +
          money(deliveryMin - subtotal) +
          " more.";
        minEl.className = "pack-hint warn";
      } else {
        minEl.textContent = "";
        minEl.className = "pack-hint";
      }
    }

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

  // ── Delivery ZIP ────────────────────────────────────────

  const zipInput = document.getElementById("delivery_zip");
  const zipFeedback = document.getElementById("zip-feedback");

  function digitsZip(value) {
    return String(value || "").replace(/\D/g, "").slice(0, 5);
  }

  function zipOk() {
    const zip = digitsZip(zipInput && zipInput.value);
    return zip.length === 5 && allowedZips.indexOf(zip) !== -1;
  }

  function checkZip() {
    if (!zipFeedback) return;
    const zip = digitsZip(zipInput && zipInput.value);
    if (zip.length < 5) {
      zipFeedback.textContent = "Enter a 5-digit ZIP in our delivery area.";
      zipFeedback.className = "pack-hint";
      return;
    }
    if (allowedZips.indexOf(zip) !== -1) {
      zipFeedback.textContent = zip + " is in our delivery area.";
      zipFeedback.className = "pack-hint ok";
    } else {
      zipFeedback.textContent = zip + " is outside our delivery area. See the map below.";
      zipFeedback.className = "pack-hint warn";
    }
  }

  if (zipInput) {
    zipInput.addEventListener("input", checkZip);
    zipInput.addEventListener("change", checkZip);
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

  // ── Sunday delivery date ────────────────────────────────

  // Dates are server-rendered radio buttons (locked dates are disabled). The
  // server re-checks the date, the cutoff, the ZIP and the minimum on submit;
  // this only gives friendlier messages than the browser default.
  const dateLabel = document.getElementById("pickup-selected-label");

  form.addEventListener("submit", function (e) {
    const chosen = form.querySelector('input[name="pickup_date"]:checked');
    if (!chosen) {
      e.preventDefault();
      if (dateLabel) {
        dateLabel.textContent = "Please choose an available Sunday delivery date.";
        dateLabel.className = "pack-status warn-box";
        dateLabel.scrollIntoView({ behavior: "smooth", block: "center" });
      }
      return;
    }
    if (zipInput && !zipOk()) {
      e.preventDefault();
      checkZip();
      if (zipFeedback) {
        zipFeedback.className = "pack-hint warn";
        zipFeedback.scrollIntoView({ behavior: "smooth", block: "center" });
      }
      zipInput.focus();
      return;
    }
    const minEl = document.getElementById("delivery-min-feedback");
    if (currentSubtotal() < deliveryMin && minEl) {
      e.preventDefault();
      recalc();
      minEl.scrollIntoView({ behavior: "smooth", block: "center" });
    }
  });

  checkZip();
  recalc();
})();
