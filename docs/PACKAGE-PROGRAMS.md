# One package for the PC and Core

Requires UltraBar Studio 0.52.95 or later on Windows or Ubuntu. Existing settings, scene layouts, live sources and Android apps retain their original compatibility floors when they do not use the features below.

The user installs one Store entry, changes settings in Studio and chooses **Deploy to Core**. The package defines what to calculate or display and how to react. Studio validates those instructions, supplies approved data sources, protects credentials and transports the result. The host executes a limited set of operations. It never imports Python, JavaScript or DEX from a widget.

| Package | PC portion | Core portion |
| --- | --- | --- |
| Native widget | `widget.json` supplies the settings, provider bindings, optional calculations and image processing | The same file supplies the layouts, interaction regions, sounds or keyframes. Deploy compiles these into card frames, controls and local playback instructions. |
| Signed Android app | The APK can include `assets/studio-settings.json`, `assets/studio-desktop.json` and bundled widget definitions | Android runs the signed app. Its own receivers handle settings and optional activity notifications. A bundled widget can add native cards using the same Store entry. |

Use stable package IDs, widget IDs and setting keys. A draft stores the user's selections. At update and deploy, Studio resolves the current installed descriptor, validates existing selections and supplies defaults for new settings. Keep older choices valid when adding new ones. To remove an app, remove its placements and background entry and deploy before removing the package from the library.

## Native programs

Add `program` inside `widgets[].studio` with panel API 2. Program API 1 accepts a `pc` object and optional `core` instructions, up to 24 KiB combined. Ordinary settings and layouts stay in the same panel and retain their 32 KiB limit. The complete JSON file must fit 128 KiB. See [the common validator](../workspace/program_contract.py).

### Image sequences

Use `kind: "slideshow"`, `sources: {"photos":"local.photos"}` and a string field named `photos` with an empty default and `maxLength: 2048`. The following program works with that field alone.

```json
{
  "api": 1,
  "pc": {
    "album": {"fit":"cover", "order":"listed", "removeLabel":"Remove photo"}
  },
  "core": {
    "sequence": {
      "intervalSeconds": 6,
      "effect": "dissolve",
      "effects": {
        "dissolve": {
          "durationMs": 800,
          "easing": "smooth",
          "incoming": [[0,0,1,0,0], [1,1,1,0,0]]
        }
      }
    }
  }
}
```

Use a literal or a `$field` reference for fit, order, interval and effect. Fit accepts `cover` or `contain`, order accepts `listed` or `reverse`, and the interval is an integer from 2 through 3600 seconds. A choice field must cover exactly the effect names. An effect can be `null` for a cut or a pair of tracks with a shared duration and easing. Omit `outgoing` to keep the current picture fully visible underneath.

Each track has 2–12 keys of `[time, opacity, scale, x, y]`. Time increases from 0 to 1. Opacity ranges from 0 to 1, scale from 0.25 to 4, and translations from −1 to 1 card widths or heights. Scale is centered. Incoming ends and outgoing starts at full opacity, scale 1, translation 0. Use `linear` or `smooth` interpolation. Durations range from 80 to 3000 ms and must leave at least 250 ms before the shortest interval ends.

For a new transition, add an option to the effect selector and define its keyframes in the package. Studio and Core already interpolate those keys. A card starts a transition after decoding the next image. A single picture is still. Local images remain on the PC. Core shares four compressed frames across cards and retains an extra decoded frame only during a transition. The PC preview honors reduced motion. See [Photo Slideshow](https://github.com/qlerup/ultrabar-photo-slideshow/blob/main/widget.json).

### PC calculations and layout

With a layout, `pc.values` supplies an ordered list of named calculations. The list supplies the entire values object, including the title if needed. Bind a flat text layer to `@reading` or a panel text node to `{values.reading}`. The example works in a `scene` or CPU widget.

```json
{
  "api": 1,
  "pc": {
    "values": [
      ["title", "@card.title"],
      ["usage", "@metrics.cpu"],
      ["reading", ["if", ["number", "@values.usage"], ["concat", ["round", "@values.usage"], "%"], "Unavailable"]]
    ]
  }
}
```

Paths begin with `@`. Every card can read `card.title`, `card.small`, its own `settings` and previously calculated `values`. CPU, memory, GPU, drive and scene widgets can use `metrics`. Additional inputs depend on the source, including `printer`, `entity`, `live` and the selected drive `page`. Numeric path components select list entries, such as `@page.0.percent`. Missing paths yield null. A program is limited to 64 bindings, 512 expression nodes and 12 nested levels. Forward references, loops, code evaluation, system calls and network requests are unavailable.

| Operation | Arguments and result |
| --- | --- |
| `if`, `match` | A condition and two branches, or a key followed by case/result pairs and a final fallback. Only the chosen result is evaluated. |
| `eq`, `not`, `all`, `any`, `has` | Equality, inversion, boolean tests and membership of a string in a list or object |
| `first`, `concat` | First non-null, nonempty string or other value (including false or zero), or joined text and numbers capped at 256 characters |
| `number`, `round`, `fixed`, `floor` | Numeric test, optional precision, formatted decimal with required precision, integer floor. Precision is 0–6. |
| `sub`, `mul`, `div`, `mod`, `clamp` | Arithmetic with two operands or a value, minimum and maximum. Missing operands and division by zero yield null. |
| `rgb`, `flags` | Three byte values to a hex color, or a list of supported actions to boolean flags |

For `pc.drives`, use the `pc.drives` source and supply `intervalSeconds`, `large` and `small` page lengths (1–8), and `allLabel`. For the Home Assistant provider, `pc.entityPicker` supplies the connection and selector labels and `core.feedback` supplies pulse, hold and fade timings and captions. The trusted provider handles credentials and enforces entity capabilities. See [Drive Usage](https://github.com/qlerup/studio-drive-usage/blob/main/widget.json) and [Home Assistant](https://github.com/qlerup/Home-Assistent-Sync/blob/main/build_layout.py).

## Signed desktop capabilities

Use the identical JSON object in source `studio-desktop.json`, APK `assets/studio-desktop.json` and `manifest.desktop`. Include the source file with the Store submission. Use API 1 and a plain-text help message up to 600 characters. The descriptor must fit 8192 bytes. Ordinary settings use [settings API 1](APP-SETTINGS.md).

```json
{
  "api": 1,
  "help": "Choose whether to display activity on Core.",
  "activity": {"intervalSeconds":5, "bindings":{"showViewer":"Viewer.exe"}}
}
```

Activity is optional. Bind up to 16 exact executable names to distinct boolean settings that default to false. Studio lists the names in its installation and settings UI. Comparison is case-insensitive. Sampling intervals are 5–60 seconds. Keep Studio connected. Only settings enabled in a completed deployment of this package on the selected Core are used. Studio checks the device and installed APK digest and sends a heartbeat while the program runs, then a stop event. The app should expire stale heartbeats and verify that the setting is enabled.

Declare an enabled, exported `.StudioActivityReceiver` protected by `android.permission.DUMP`. The action is the Android package ID followed by `.STUDIO_ACTIVITY`. Extras are a string `setting` and boolean `active`. Process lists, paths, command lines and credentials are never sent. The package cannot choose a different receiver, launch a process or request an arbitrary command. The separate `presence` capability is restricted to the existing signed PC Standby provider. Its `reconnectSeconds` may be 5, 10, 15 or 20.

## Testing an app-only update

1. Load a native package with **Install from folder**, configure a card and save a draft. APK tests need the manifest and signed APK.
2. Keep the same Studio build. Change an expression, label, track or layout in the package. Keep its IDs and setting keys. Increase the release version, rebuild and sign an APK if applicable and refresh any declared checksums.
3. Reinstall the updated package. Verify the changed preview and existing card settings. Test independent instances, both sizes and any missing input or offline state. Use an authorized test Core for hardware acceptance.
4. Publish one stable app release and one Store submission. A new platform release is necessary only when a required operation, provider or protocol is absent from the host.

## Local audio for expanded scenes

Studio 0.52.97 adds program API 1 pc.audio to scene widgets with an expanded layout. See [Soundboard](https://github.com/qlerup/ultrabar-soundboard) for a complete example. Use slots (2?5), clips (1?16 distinct setting names mapped to tap rectangles), stop (one rectangle), microphone, output, monitor, voiceGain and clipGain. Each rectangle is [left, top, width, height] in thousandths of the expanded panel. Stop is checked first. Match each rectangle to the corresponding artwork. A new clip replaces the playing one.

Use distinct string fields with empty defaults and maxLength 128 for the clips and three devices. Use integer percentages for both gain fields. In the layout, {settings.fieldName} displays the selected clip label. Package code cannot provide paths, executable actions or default devices. Studio imports MP3 files up to 3,000,000 bytes and 60 seconds into its local audio directory. The profile stores references and labels. The PC validates deployed selections, resolves taps by placement and current session, and mixes at 48 kHz. A preview never starts audio.

On Windows the destination is VB-CABLE. On Ubuntu configure a virtual sink and select its monitor as the chat input. Use headphones for optional local monitoring. Microphone selection is opt-in. The microphone remains routed while connected, including folded cards and other profiles. Remove the selection and deploy again to disable it. Stop affects clips only. Cards sharing a destination must share voice settings and monitoring.

### Optional audio setup in Studio 0.52.99

Studio 0.53.0 adds optional pc.audio.library with three required tap rectangles named previous, next and home. With this enabled, clips defines the ordered visible slots per page. Place all clip fields together on one settings tab. Studio shows a folder browser and group editor. The first field stores an opaque PC-local playlist reference. Legacy imports remain usable. Use {settings.audioGroup} and {settings.audioPage} for navigation labels. Only the visible page is rendered. The PC resolves local mono/stereo MP3 and WAV files on demand (60 seconds per clip through Studio 0.53.2). Each group has its own pages.

From Studio 0.53.3, the package can opt into horizontal paging with `pc.audio.library.swipe` set to `true`. Swiping left advances and swiping right goes back, including inside groups. Omit the field or use `false` for buttons only. The previous, next and home rectangles remain required. Declaring the field requires minStudioVersion 0.53.3 or later. Studio 0.53.2 enabled swipes automatically for all multi-page audio libraries. Packages and Core cannot choose filesystem paths.

Studio 0.53.3 streams local library files in bounded chunks. A package can set pc.audio.library.progress to {"color":"#58E6C6","opacity":34,"radius":12} to fill the active clip rectangle from left to right. Use a six-digit RGB color, integer opacity from 1 to 60 percent and a corner radius of 0 to 100 pixels. Omit progress to disable it. Requires minStudioVersion 0.53.3. Core receives the page token, pad index and 48 kHz playback counters. No audio or file paths are transferred.

An audio widget may declare setup inside program.pc.audio. The approved provider is vb-cable-46. Supply trigger firstOpen or manual and six plain strings (missing, retry, starting, opened, ready, linux), each 1 to 240 characters. Omitting setup disables setup requests. See [Soundboard 1.0.1](https://github.com/qlerup/ultrabar-soundboard/blob/v1.0.1/widget.json).

On Windows the output field requests setup only if no supported destination exists. The firstOpen attempt is recorded once per user and provider, including cancellation or failure. Retry is manual. The desktop checks the installed widget and starts only the trusted provider after verifying the archive. Windows handles elevation and the vendor handles installation. Packages cannot supply download URLs, commands or executable paths. Ubuntu displays the package-provided guidance only.
