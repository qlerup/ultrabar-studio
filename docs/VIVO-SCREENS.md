# VivoCube screen pictures

Choose Module actions, select the VivoCube, then use Vivo screen picture.
Upload a static PNG/JPG/WebP up to 2 MB, or choose Use action icon. Adding a
website action supplies a default globe; a PC program supplies its executable
icon where available. A custom uploaded picture is preserved when editing actions.

This editor creates one full-screen button, using the selected Cube's existing
button ID or 101 for a new Cube. The image is shared across profiles and press
variants. Existing multi-button layouts must not be replaced while other button
actions remain assigned. Clear screen & actions asks for confirmation, clears
that Cube's actions across profiles, and prepares a blank screen for Deploy.
Other modules are preserved. Undo and local draft saving support these changes.

Deploy backs up original Core preferences and cached Vivo archives, preserves
existing gateway/network configuration, registers the picture button on Core,
then uploads the actual RGB565/alpha artwork package through Core's vendor
service. Core's module supervisor briefly rebuilds its endpoint registration.
Studio pauses a running Screen Sync service during button registration and
picture transfers, then restores its saved mode even if an upload fails.
Deploy finishes the pictures before starting background apps or applying their
settings, which can trigger a new screen power command.

Each new transfer requires firmware acknowledgement and an exact readback of
the uploaded bytes. Core can cache the file before the Cube accepts it.
Studio retries explicit firmware timeouts up to three times. If confirmation
still fails, Studio stops before sending the layout. Your draft and local
backups remain available. A saved preview shows the cached picture, which
may differ from the physical display.

## Retrying a deployment

Since 0.52.96, Studio records each pending transfer locally and saves its
package digest after confirmation. On retry it checks the button registration
and cached artwork again. A Cube that already confirmed the same picture can
be skipped even if another Cube timed out. Changed pictures, pressed images
and button assignments are checked separately for each Cube.

Earlier Studio builds could record different operating-system markers in the
gzip header for identical screen packages. Studio now writes a consistent
marker and ignores only that byte when comparing existing pictures. A fresh
transfer still requires an exact match.

## Screen settings

If you use Vivo Screen Sync, update it to 1.1.1 in the Store and deploy your
saved draft. The app controls display power and keeps the screens in their
current state during the wake delay. Picture transfers work independently
of this optional app.

Backups and image cache are local Studio data under %LOCALAPPDATA%/UltraBar Studio
on Windows. Keep Studio running for website and PC program actions.

Studio automatically rounds the corners of uploaded pictures and action icons.
The preview uses the same renderer as the normal and pressed device artwork.
Studio retains the original uploads.
