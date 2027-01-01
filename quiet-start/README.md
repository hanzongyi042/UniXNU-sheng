# Quiet startup for sheng (12 GB)

This experiment builds two UEFI firmware volumes on a standard hosted macOS runner. Both target sheng's 12 GB memory map and the macOS 27 profile. The runner uses pinned public sources. Firmware is returned encrypted for local inspection. The outputs are raw firmware volumes and do not boot directly as Android images.

* B is the two-stage six-colour reference, with `-noprogress` on a clean automatic boot.
* D uses the same B configuration, with a single white-on-black design in the early boot logo and the automatic selection screen. D omits the `-v` trial from C. Neither image controls the final screen rendered by the OS.

A short volume key press during the automatic selection interval of about 1.4 seconds opens the standard menu. A failed handoff that returns to the boot manager also opens the menu. This cannot recover a hard hang after handoff. Manual menu selection preserves the configured boot arguments. The confirmation for data initialization stays in place.

D reads the black-background asset from Apple's [IOGraphics source](https://github.com/apple-oss-distributions/IOGraphics/blob/76285384ff0ce63965a21b8023bf6d7e447fcc19/IOGraphicsFamily/AppleLogo2X.h) at build time. Its boot resources use the same centred antialiased pixels in both stages. B uses Rob Janoff's historical mark from [Wikimedia Commons](https://commons.wikimedia.org/wiki/File:Apple_Computer_Logo_rainbow.svg). Apple marks belong to Apple. This independent project is not affiliated with Apple or Xiaomi.
