# Live widget API 1

Use this API when your Android app owns the service client and a widget needs
its live readings. Studio 0.52.92+ on Windows and Ubuntu handles connection
storage, deployment, polling and rendering. Your signed app runs on Core.
It chooses the service, performs authentication, computes results and provides
all widget layouts. No app-specific desktop code is required.

## Try a connection

1. Install the package in Studio, connect Core and drag a bundled widget onto the bar.
2. Select the card. Fill out the package settings and, if requested, use **Save connection**.
   This saves the secret immediately on this computer. Other settings belong to the draft.
3. Save and Deploy to Core. Studio installs the APK and starts polling. The first
   service check runs on Core after deployment. Keep Studio connected. Core needs
   network access if your app uses an online service.
4. Tap the card to expand it. Use **Preview unfolded widget** in Studio to see the
   latest deployed data for matching settings. A changed filter needs another Deploy.
5. **Forget connection** removes the desktop secret for this widget type and Core.
   Revoke credentials separately at the service. An app may already have received them.

## Device login for live widgets

Studio 0.52.93 adds an optional OAuth adapter to Live widget API 1. The first
supported provider is GitHub device flow. A signed app can reuse it without
changing Studio. New service origins require a reviewed adapter. Packages never
supply endpoint URLs, scripts, scopes or client secrets.

Register a public GitHub App under the Store publisher's account, enable Device
Flow and request only the read permissions your feature needs. Disable webhooks
if unused. Add this to the existing studio.live object, keeping secretLabel for
the manual fallback.

```json
"oauth": {
  "provider": "github-device",
  "app": "your-public-app-slug",
  "repositoryField": "repositories"
}
```

The optional repositoryField must refer to a declared string setting. It stores
a comma-separated list of names. A blank selection means all accessible owned,
non-archived repositories in the personal installation. Users can narrow access
on GitHub, then refresh the picker. Changing checkboxes filters the card only.
Deploy changes to send the selection to Core. Without repositoryField Studio
only shows the account and connection controls.

Studio resolves the public client ID from the app slug, checks the publisher and
read-only permissions, then opens github.com/login/device in the user's browser.
Enter the displayed code only at GitHub. Approve access and install the app on
your personal account when prompted. Select Refresh repositories after changing
the installation. If the code expires or is declined, start again.

The desktop protects the account and rotating tokens together. Expiring device
tokens renew on demand. Only the access token travels to the APK inside sealed.
An OAuth read also includes authorization with provider github-device and a
numeric installation ID (zero if unavailable). Treat zero as setup required
when your app needs an installation. Recheck access on each request. Manual
tokens keep the original read envelope. Disconnect removes local credentials.
Revoke authorization at GitHub to invalidate service-side access.

See [GitHub device authorization](https://docs.github.com/en/apps/creating-github-apps/authenticating-with-a-github-app/generating-a-user-access-token-for-a-github-app)
and [refreshing user tokens](https://docs.github.com/en/apps/creating-github-apps/authenticating-with-a-github-app/refreshing-user-access-tokens).

## Declare a widget

Submit one signed corebar-app with minStudioVersion 0.52.92 or newer. Include the
same widgetApi 1, studio-native-v1 object in widget.json, assets/ultrabar-widgets.json
inside the APK and manifest.bundledWidgets. Each live widget uses kind scene.
Here is a minimal widget entry for the widgets array.

```json
{
  "id": "weather",
  "name": "Weather",
  "kind": "scene",
  "studio": {
    "api": 2,
    "live": {
      "api": 1,
      "interval": 120,
      "pageSeconds": 10,
      "expandedSlots": 5,
      "secretLabel": "Weather API key"
    },
    "layout": {
      "small": {"elements": [{"op":"text","box":[50,100,900,800],"text":"{values.live.data.temp}","size":24}]},
      "large": {"elements": [{"op":"text","box":[50,100,900,800],"text":"{values.live.data.temp}","size":44}]},
      "expanded": [{"op":"text","box":[50,100,900,800],"text":"{values.live.data.forecast}","size":30}]
    }
  }
}
```

Set interval to 30–3600 seconds between completed requests. Optional pageSeconds
is 3–120 (default 10), expandedSlots is 2–5 (default 3). Omit secretLabel for a
public data source. Use studio.settings API 1 for ordinary per-card values such
as a city. Keep credentials out of defaults, fields, backups and logs.

## Implement the receiver

Keep the normal exported launcher activity. Add this inside application.
Do not request DUMP as an app permission.

```xml
<receiver android:name=".StudioLiveReceiver"
    android:exported="true" android:permission="android.permission.DUMP"/>
```

Studio verifies the connected serial and installed base APK SHA-256, then uses
the ordinary app UID and the private directory files/ultrabar-live. This requires
a trusted root-enabled ADB connection, a single APK and a user-0 app UID.
The explicit broadcast action is your package ID followed by .STUDIO_LIVE.
Read request.json, delete it after reading and atomically replace response.json
before finishing the broadcast. Use goAsync with bounded network timeouts.
Finish well within the Android broadcast deadline and Studio's 55-second timeout.
No work runs inside the launcher process.

Both files contain UTF-8 JSON. Copy api (integer 1) and the unpredictable revision
from each request. The widget field identifies your widget entry. Studio serializes
requests. A response for another revision is discarded.

* For operation key, return publicKey as standard base64 DER SubjectPublicKeyInfo
  for a 2048-bit RSA key. Keep the private key in Android Keystore.
* For operation read, settings contains the package-owned per-card settings.
  Decrypt sealed using RSA-OAEP with SHA-256, MGF1 SHA-1 and an empty label.
  It is standard base64 ciphertext for at most 190 UTF-8 bytes. Without a secret
  field Studio skips key and sends an empty sealed string.
* Return pages, a nonempty array of display objects. Each page becomes
  values.live.data. Repeat totals on every page if the compact view needs them.

```json
{"api":1,"revision":"example","operation":"read","widget":"weather","settings":{"city":"Aarhus"},"sealed":""}
```

```json
{"api":1,"revision":"example","pages":[{"temp":"12 °C","forecast":"Rain after 16:00"}]}
```

The example read request assumes secretLabel was omitted. Requests are at most
32 KiB and responses at most 128 KiB. Arrays support 256 items, with 16 shown per
layout grid. Use up to six levels below pages, ASCII identifier keys up to 64
characters starting with a letter, printable strings up to 160 characters,
booleans and finite numbers of magnitude at most 10^15. Omit absent values.
Use when and equals on values.live.status for setup, deploy, loading, ready,
error and offline. Return service-specific error messages as safe display data
on a ready page. Never return credentials, exception dumps or raw server responses.

## Trust and tests

Only give a trusted app a least-privilege credential. Studio protects it with
Windows DPAPI or the Ubuntu desktop keyring and scopes it by Core serial, Store
ID, Android package, signer and widget type. All instances of that type share
it. Saving a replacement can affect an already running card immediately. The
recipient app can decrypt it. Use trusted USB or an isolated trusted ADB network.
Encryption does not authenticate a compromised Core. Rendered data can be seen
on the bar and by Studio. Treat private repository names as visible information.

Test missing credentials, a wrong APK, failed authorization, no results,
multiple pages, two cards with different settings, a disconnected Core and
reconnection. Verify that changing the package layout works in the same Studio.
Use the [GitHub Repos example](https://github.com/qlerup/ultrabar-github) for
a complete receiver, service client, layout generator and build instructions.
