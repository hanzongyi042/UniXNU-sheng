# Quiet single-system startup for sheng (12 GB)

This experimental branch builds the UEFI firmware only. It targets the original 12 GB memory map and the macOS 27 profile. No personal installation image is part of the workflow.

During the normal boot selection window, a centred six-colour logo replaces the menu for about 1.4 seconds. A short volume key press during the logo opens the standard menu. A failed handoff that returns to the boot manager also opens the menu. This cannot recover a hard hang after handoff. The existing confirmation for data initialization stays in place.

The early Silicium boot graphic uses the same centred artwork. Only the normal system logo is changed. The reference is now firmware B, which appends `-noprogress` on a clean automatic boot. Experimental firmware C adds only `-v` to the same handoff to test whether late boot graphics differ. The macOS profile's separate `vc-text` opt-in stays off. This does not guarantee silence or removal of any logo shown by the OS. Booting manually through the menu keeps the configured arguments untouched. No stored boot arguments, kernel binaries or volume contents are modified by this source change.

Both firmware volumes are built on a standard hosted macOS runner from pinned upstream revisions. They are returned encrypted for a local comparison. Neither volume is a flashable Android boot image.

The artwork is the historical Apple Computer mark designed by Rob Janoff. [Source and attribution on Wikimedia Commons](https://commons.wikimedia.org/wiki/File:Apple_Computer_Logo_rainbow.svg). The mark belongs to Apple. This independent project is not affiliated with or endorsed by Apple or Xiaomi.
