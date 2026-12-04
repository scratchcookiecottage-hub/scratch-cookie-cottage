/* Direct print for the SCC Admin Android app (window.SCCPrinter).

   Any admin page whose PDF pages are already the label size can use this.
   Dots = page points / 72 * 203, so a 4×2 in label and a 2×2 in sticker
   take the same bridge. In a normal browser SCCPrinter is missing and
   bind() does nothing; Preview or Download stays available.

   SCCDirectPrint.bind({
     printButton, downloadButton, statusEl, printerBar, printerNameEl,
     changeButton, testButton,
     url: function () { return absolute URL of the PDF; }
   });
*/
(function () {
  function bridge() {
    return window.SCCPrinter || null;
  }

  function parse(raw) {
    if (!raw) return null;
    if (typeof raw === "object") return raw;
    try {
      return JSON.parse(raw);
    } catch (err) {
      return null;
    }
  }

  function showPrinter(el, info) {
    if (!el) return;
    var name = info && info.name ? info.name : "not selected";
    el.textContent = name;
  }

  window.SCCDirectPrint = {
    present: function () {
      return !!bridge();
    },

    bind: function (opts) {
      if (!this.present()) return false;
      opts = opts || {};
      var printer = bridge();
      var statusEl = opts.statusEl;

      if (opts.printButton) opts.printButton.hidden = false;
      if (opts.downloadButton) opts.downloadButton.classList.add("secondary");
      if (opts.printerBar) opts.printerBar.hidden = false;

      function setStatus(text) {
        if (!statusEl || !text) return;
        statusEl.hidden = false;
        statusEl.textContent = text;
      }

      var extras = opts.extraPrints || [];

      function setBusy(busy) {
        if (opts.printButton) opts.printButton.disabled = busy;
        if (opts.testButton) opts.testButton.disabled = busy;
        extras.forEach(function (item) {
          if (item.button) item.button.disabled = busy;
        });
      }

      window.sccPrinterEvent = function (raw) {
        var ev = typeof raw === "string" ? parse(raw) : raw;
        if (!ev) return;
        if (ev.type === "printer") {
          showPrinter(opts.printerNameEl, ev);
          setStatus(ev.message);
          return;
        }
        setStatus(ev.message);
        if (ev.type === "progress") setBusy(true);
        if (ev.type === "done" || ev.type === "error") setBusy(false);
      };

      try {
        showPrinter(opts.printerNameEl, parse(printer.printerJson()));
      } catch (err) {
        showPrinter(opts.printerNameEl, null);
      }

      if (opts.printButton) {
        opts.printButton.addEventListener("click", function () {
          var url = "";
          try {
            url = opts.url ? opts.url() : "";
          } catch (err) {
            url = "";
          }
          if (!url) {
            setStatus("Nothing to print.");
            return;
          }
          setBusy(true);
          setStatus("Sending to the printer…");
          try {
            printer.printUrl(url);
          } catch (err) {
            setStatus("Could not start printing.");
            setBusy(false);
          }
        });
      }

      extras.forEach(function (item) {
        if (!item || !item.button) return;
        item.button.hidden = false;
        if (item.downloadButton) item.downloadButton.classList.add("secondary");
        item.button.addEventListener("click", function () {
          var url = "";
          try {
            url = item.url ? item.url() : "";
          } catch (err) {
            url = "";
          }
          if (!url) {
            setStatus("Nothing to print.");
            return;
          }
          setBusy(true);
          setStatus("Sending to the printer…");
          try {
            printer.printUrl(url);
          } catch (err) {
            setStatus("Could not start printing.");
            setBusy(false);
          }
        });
      });

      if (opts.changeButton) {
        opts.changeButton.addEventListener("click", function () {
          try {
            printer.choosePrinter();
          } catch (err) {
            setStatus("Could not open the printer list.");
          }
        });
      }

      if (opts.testButton) {
        opts.testButton.addEventListener("click", function () {
          setBusy(true);
          setStatus("Sending a test label…");
          try {
            var testW = Number(opts.testWidthMm);
            var testH = Number(opts.testHeightMm);
            if (testW > 0 && testH > 0 && printer.testPrintMm) {
              printer.testPrintMm(testW, testH);
            } else {
              printer.testPrint();
            }
          } catch (err) {
            setStatus("Could not start the test print.");
            setBusy(false);
          }
        });
      }

      return true;
    },
  };
})();
