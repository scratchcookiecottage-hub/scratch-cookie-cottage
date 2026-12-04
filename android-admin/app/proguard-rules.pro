# WebView admin wrapper. Keep the print bridge methods the page calls.
-keepclassmembers class com.scratchcookiecottage.admin.PrinterBridge {
    @android.webkit.JavascriptInterface <methods>;
}
