# Live widget API 1

## Standalone desktop widgets from Studio 0.52.93

Use a `corebar-widget` with no Android permissions and minStudioVersion 0.52.93.
A scene widget with Studio panel API 2 can declare a desktop connection. The
package supplies the sign-in buttons, URLs, query, fields, metrics and layout.
Studio runs the same limited client for each package. No package scripts run.
The editor shows the connection before Deploy. Deploy never starts login.
Keep Studio running and connected to update the images shown on Core.

### Declare the source

Set `studio.live` to an object like this one from
[GitHub Repos](https://github.com/qlerup/ultrabar-github/blob/v1.3.0/widget.json).

```json
{
  "api": 1,
  "interval": 120,
  "expandedSlots": 5,
  "pageSeconds": 10,
  "desktop": {
    "clientId": "Iv23lieoBaYRSh5nVJYo",
    "deviceUrl": "https://github.com/login/device/code",
    "verifyUrl": "https://github.com/login/device",
    "tokenUrl": "https://github.com/login/oauth/access_token",
    "manageUrl": "https://github.com/apps/ultrabar-github-repos/installations/new",
    "queryUrl": "https://api.github.com/graphql",
    "query": "query($after:String){viewer{login repositories(first:50,after:$after,ownerAffiliations:[OWNER],isArchived:false){pageInfo{hasNextPage endCursor} nodes{name stargazerCount forkCount issues(states:OPEN){totalCount} pullRequests(states:OPEN){totalCount}}}}}",
    "account": "viewer.login",
    "collection": "viewer.repositories",
    "name": "name",
    "metrics": {
      "issues": "issues.totalCount",
      "prs": "pullRequests.totalCount",
      "stars": "stargazerCount",
      "forks": "forkCount"
    },
    "sum": [
      "issues",
      "prs"
    ],
    "selection": "repositories",
    "sort": "sort",
    "active": "onlyOpen",
    "pageSize": 5,
    "labels": {
      "account": "GitHub account",
      "connect": "Sign in with GitHub",
      "switch": "Switch account",
      "disconnect": "Sign out",
      "manage": "Manage GitHub access",
      "refresh": "Refresh repositories",
      "all": "All repositories"
    }
  }
}
```

Register a public OAuth device client once. Each user approves their own
account. Use HTTPS paths on the same public host, with an optional api.
subdomain for the query. Redirects and client secrets are unsupported.
The provider must accept form POSTs with client_id and return JSON with a
verification_uri matching verifyUrl, user_code, device_code and expires_in.
Studio opens verifyUrl in the browser, polls while the panel is open and
refreshes expiring tokens if the provider supports public-client refresh.
Manage opens manageUrl. Verify the domains and query during package review.

Define three settings fields whose keys match selection (string, empty for all,
comma-separated names otherwise), sort (choice of name, total or a metric)
and active (boolean to hide zero totals). The panel renders selection as a
checklist populated by the query. Use unique names without commas. The query
receives an after cursor and returns a connection with nodes and pageInfo
(hasNextPage and endCursor). Paths are relative to data for account and
collection, and relative to each node for name and integer metrics.
Return at most 2,000 items in 40 requests and 1 MiB per response.

Read values.live.status (setup, loading, ready, error or offline) from the
scene. values.live.data provides ready, login, count, page, rows, every metric
sum and total across selected rows. Each row has name, metrics and total.
Use pageSize to control the row count and expandedSlots for the unfolded width.

Studio protects tokens with Windows DPAPI or the Ubuntu keyring. Cards with
the same package ID, publisher, widget ID and source share one desktop login
across profiles and devices. Changing the source requires authorization again.
Disconnect clears the current local connection. Revoke provider access separately.
Account and item names can appear in the preview and on the shared display.

### Notifications and horizontal paging in Studio 0.52.94

Set minStudioVersion to 0.52.94. For a desktop source, set
`studio.live.swipe` to true and supply an expanded layout. On Core, swipe
left for the next page or right for the previous one. Pages wrap. The card
holds the selected page for 30 seconds before resuming automatic rotation.
Swipe down still closes the expanded view. Deploy to update the Core runtime.

Add a boolean field in studio.settings for each switch and a notification
template in studio.notifications. Bind up to four event names to a desktop
metric and switch in studio.live.changes. For example, merge these keys into
the corresponding objects of a desktop panel.

```json
{
  "notifications": {
    "arrival": {"title":"New item","message":"New activity in {source}","kind":"info"}
  },
  "live": {
    "swipe": true,
    "changes": {"arrival":{"metric":"latest","enabled":"notify"}},
    "desktop": {"metrics":{"latest":"recent.nodes.0.number"}}
  }
}
```

Declare notify as a boolean field. Use a monotonically increasing integer
per item. The path segment 0 selects the first array element and yields
zero for an empty list. Include this data in your package query. The first
successful sample sets a baseline for each selected item. Increases post
silent banners through Core Notifications on the connected Core, including
changes outside the visible page. The display filter does not restrict
monitoring. Previews never post. Multiple increases can share a banner.
Studio spaces banners by at least five seconds and drops stale events.
The service can skip delivery while Core sleeps or the queue is full.
No event history is synchronized. See [GitHub Repos 1.4](https://github.com/qlerup/ultrabar-github/blob/v1.4.0/widget.json).

## Signed Core app widgets from Studio 0.52.92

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
Use the [GitHub Repos example](https://github.com/qlerup/ultrabar-github/tree/v1.0.0) for
a complete receiver, service client, layout generator and build instructions.
