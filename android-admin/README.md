# Scratch Cookie Cottage — Admin app (Android)

A small Android app that opens the existing `/admin` portal. The public website no longer shows an Admin button. You can still open `/admin` in any browser.

## Install on your phone

One-time setup, if Android Studio is not installed yet:

1. Install [Android Studio](https://developer.android.com/studio).
2. Open the folder `Documents\scratch-cookie-cottage\android-admin`.
3. Let it download the Android SDK when prompted.
4. Plug in your phone with **USB debugging** on (Settings → About phone → tap Build number 7 times, then enable USB debugging), **or** use an emulator.
5. Click the green **Run** button.

The app is installed only on that phone. It is not on the Play Store.

## First launch

The app opens the live site by default:

`https://www.scratchcookiecottage.com`

Log in with the same admin username and password as the website. The three-dot menu has Refresh, Admin home, and Site address.

## Install version 1.9 over the copy already on the phone

This build is versionName **1.9**, versionCode **11**. It is still a debug APK, signed with the debug keystore on the PC that builds it, and it is not on the Play Store.

On the Windows PC that installed the current app (Android Studio, USB debugging on):

1. Open the `android-admin` folder in Android Studio and let it download the SDK if it asks.
2. In that folder, build the debug APK:

   `gradlew.bat assembleDebug`

3. Install it onto the Pixel:

   `adb install -r app\build\outputs\apk\debug\app-debug.apk`

4. Confirm the version under Android Settings → Apps → SCC Admin is **1.9**.

`adb install -r` only replaces the app when the new APK is signed with the same debug key as the one already installed. That is the debug keystore on that Windows PC (`%USERPROFILE%\.android\debug.keystore`). An APK built on another machine will not match. If Android says the signatures do not match, uninstall SCC Admin and install again. Uninstalling clears a custom site address; the app then uses `https://www.scratchcookiecottage.com`.

The **Print** button is part of the website, not only the APK. It shows up after this change is on the site the app loads. Installing the APK alone does not add the button to the live site.

## Print on the MUNBYN ITPP130B

The printer speaks TSPL over Bluetooth Classic (SPP). Its self-test name is **ITPP130B-A373**, PIN **0000** if Android asks. Pair it once in Android Settings → Bluetooth while the printer is on. The app does not scan and does not open the system pairing screen.

The first job to print is the **2 in round logo stickers**, in the stickers section of **Print labels**. Each sticker page is 2×2 in. The cookie labels on the same page are the 4×2 thermal PDF (one label per page). Both downloads are those thermal files. There is no Avery sheet.

1. Pair **ITPP130B-A373**. Load the round sticker roll (gap or black mark).
2. Open SCC Admin, log in, and open **Print labels**. Scroll to **Print stickers**.
3. The page shows **Printer: ITPP130B-A373 · Change · Test print** when this app is wrapping the page. Tap **Test print** before a stack. That test is one 2×2 in sticker, the same size as the roll.
4. Read it, set how many, then tap **Print** in the stickers section. The status line counts them: “Printing 3 of 10”. Cookie labels use the **Print** button above that, and that file is the same 4×2 PDF as Download 4×2 PDF.

**Change** lists paired devices and can forget the saved printer. The app remembers the choice. It auto-picks a paired device whose name starts with `ITPP130B` or `MUNBYN` when nothing is saved and only one matches. If several match, or none do, it asks.

**Download 4×2 PDF** and **Print stickers** (the form button) still save those PDFs. In a normal browser those are the only buttons.

### What the test sticker is checking

From Logo stickers, Test print feeds one 2×2 in label: a black bar with TOP centered in it, “SCC TEST”, two small squares (one with a white hole), and a circle the size of the sticker.

- **Polarity.** The sticker should be white with a black bar. If the whole sticker is black with white artwork, bitmap polarity is backwards. In `TsplEncoder.kt`, set `ONE_BIT_IS_WHITE` to `false` and rebuild. The unit test locks the current choice, so update that test in the same change.
- **Direction.** TOP and the black bar should be at the top of the sticker as it comes out. If the sticker is upside down, set `DEFAULT_DIRECTION` to `0`. If the text is mirrored, set `DEFAULT_MIRROR` to `1`.
- **Gap or black mark.** The circle and the bar should sit on one round sticker, not across the gap and not on the next sticker. The command is `GAP 3.00 mm,0 mm` (`DEFAULT_GAP_MM`). The printer’s self-test is gap mode with locate ADAPT, which also accepts a black-mark roll. If the image walks or the bar is clipped, try `2.0`. If the roll is black-mark only and GAP never lines up, this firmware needs `BLINE` instead of `GAP` (not sent today).

Density 8 and speed 5 match the printer’s self-test. Those are `DEFAULT_DENSITY` and `DEFAULT_SPEED`.

### If it does not print

- **Bluetooth off** — the status line says so. Turn Bluetooth on and try again.
- **Printer not found** — the printer is not paired, or it is paired under a different name. Pair `ITPP130B-A373`, or tap **Change** and pick it.
- **Bluetooth permission** — Android 12 and newer ask for nearby-devices access the first time you print. Allow it. The app does not ask for Bluetooth scan.
- **Could not connect** — the printer is off, asleep, or out of range. The app tries the standard SPP socket, then an insecure SPP socket, then RFCOMM channel 1.
- **BLE** — there is no Bluetooth Low Energy fallback. The ITPP130B is dual-mode; this app uses Classic SPP only. If all three Classic attempts fail, use **Download PDF** and the MUNBYN app.
- **Page too wide** — a Letter-size PDF is refused (the print head is about 108 mm). Logo stickers are 2×2 in pages. Cookie labels are 4×2 in pages. Download uses those same files.
