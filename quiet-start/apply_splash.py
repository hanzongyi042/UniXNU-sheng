#!/usr/bin/env python3
"""Apply the public UniXNU/sheng rainbow splash display patches to source roots.

Usage: python3 quiet-start/apply_splash.py <UniXNU-root> <uefi-sheng-root> <DarwinBoot-root>

All replacements require a unique anchor; any missing or ambiguous anchor fails
before any file is written. Only public source files are touched.
"""
from pathlib import Path
from panel_only import patch_darwin, patch_framebuffer_log, patch_gop_log
import sys

HERE = Path(__file__).resolve().parent
HEADER_NAME = "RainbowSplash.h"


class PatchError(Exception):
    pass


def replace_once(text, old, new, label):
    count = text.count(old)
    if count != 1:
        raise PatchError(f"{label}: anchor matched {count} times, expected exactly 1")
    return text.replace(old, new, 1)


def replace_between(text, start, end, new, label):
    if text.count(start) != 1:
        raise PatchError(f"{label}: start anchor matched {text.count(start)} times")
    first = text.index(start)
    if text.count(end) != 1:
        raise PatchError(f"{label}: end anchor matched {text.count(end)} times")
    last = text.index(end)
    if last <= first:
        raise PatchError(f"{label}: end anchor does not follow start anchor")
    return text[:first] + new + text[last:]


def read_source(path):
    if not path.is_file():
        raise PatchError(f"missing source file: {path}")
    raw = path.read_bytes()
    if raw.startswith(b"\xef\xbb\xbf"):
        raw = raw[3:]
    return raw.replace(b"\r\n", b"\n").decode("utf-8")


def patch_internal(text):
    old = """  CHAR16                          Info[96];         ///< Injection summary line.
  CHAR16                          Notice[96];       ///< Result of the last boot attempt.
  CHAR16                          SourceHint[96];   ///< Cached config source label for footer.
} UNIXNU_UI;"""
    new = """  CHAR16                          Info[96];         ///< Injection summary line.
  CHAR16                          Notice[96];       ///< Result of the last boot attempt.
  CHAR16                          SourceHint[96];   ///< Cached config source label for footer.
  BOOLEAN                         SplashAllowed;    ///< Clean config and driver injection for the splash.
} UNIXNU_UI;"""
    return replace_once(text, old, new, "Internal.h UI field")


def patch_main(text):
    old = """  UnicodeSPrint (
    Ui.Info,
    sizeof (Ui.Info),
    L"drivers %u loaded / %u failed    kits %u    acpi %u",
    (UINT32)Stats.DriversLoaded,
    (UINT32)Stats.DriversFailed,
    (UINT32)Config.KitsLoaded,
    (UINT32)Stats.AcpiInstalled
    );

  Countdown = TRUE;"""
    new = """  UnicodeSPrint (
    Ui.Info,
    sizeof (Ui.Info),
    L"drivers %u loaded / %u failed    kits %u    acpi %u",
    (UINT32)Stats.DriversLoaded,
    (UINT32)Stats.DriversFailed,
    (UINT32)Config.KitsLoaded,
    (UINT32)Stats.AcpiInstalled
    );

  Ui.SplashAllowed = (BOOLEAN)(
                       (Config.Error[0] == '\\0') &&
                       (Config.Notice[0] == '\\0') &&
                       (Stats.DriversFailed == 0) &&
                       (Stats.AcpiFailed == 0) &&
                       (Config.KitsSkipped == 0) &&
                       !Config.KextConfigError
                       );

  Countdown = TRUE;"""
    return replace_once(text, old, new, "Main.c splash policy")


SPLASH_C = r'''
#define RAINBOW_SPLASH_HOLD_MS    1400U
#define RAINBOW_SPLASH_POLL_MS    20U
#define RAINBOW_SPLASH_DRAIN_MAX  32U
#define RAINBOW_SPLASH_CHAR_ESC   0x001BU

typedef enum {
  UniXNUSplashBoot,
  UniXNUSplashMenu,
  UniXNUSplashFallback
} UNIXNU_SPLASH_RESULT;

STATIC
BOOLEAN
UniXNUSplashDataValid (
  VOID
  )
{
  UINTN  Row;
  UINTN  Span;
  UINTN  End;
  UINTN  X;

  if ((ARRAY_SIZE (mRainbowSplashRows) != RAINBOW_SPLASH_HEIGHT + 1) ||
      ((UINTN)mRainbowSplashRows[0] != 0) ||
      ((UINTN)mRainbowSplashRows[RAINBOW_SPLASH_HEIGHT] != ARRAY_SIZE (mRainbowSplashSpans)))
  {
    return FALSE;
  }

  for (Row = 0; Row < RAINBOW_SPLASH_HEIGHT; Row++) {
    Span = mRainbowSplashRows[Row];
    End  = mRainbowSplashRows[Row + 1];
    if ((End < Span) || (End > ARRAY_SIZE (mRainbowSplashSpans))) {
      return FALSE;
    }

    X = 0;
    for ( ; Span < End; Span++) {
      if ((mRainbowSplashSpans[Span].Length == 0) ||
          ((mRainbowSplashSpans[Span].Pixel & 0xFF000000U) != 0) ||
          ((UINTN)mRainbowSplashSpans[Span].Skip > RAINBOW_SPLASH_WIDTH - X))
      {
        return FALSE;
      }

      X += (UINTN)mRainbowSplashSpans[Span].Skip;
      if ((UINTN)mRainbowSplashSpans[Span].Length > RAINBOW_SPLASH_WIDTH - X) {
        return FALSE;
      }

      X += (UINTN)mRainbowSplashSpans[Span].Length;
    }
  }

  return TRUE;
}
''';

SPLASH_C += r'''
STATIC
EFI_STATUS
UniXNUSplashDraw (
  IN UNIXNU_UI  *Ui
  )
{
  EFI_GRAPHICS_OUTPUT_PROTOCOL   *Gop;
  EFI_GRAPHICS_OUTPUT_BLT_PIXEL  Black;
  EFI_GRAPHICS_OUTPUT_BLT_PIXEL  *Buffer;
  CONST RAINBOW_SPLASH_SPAN      *Span;
  EFI_STATUS                     Status;
  UINT32                         Width;
  UINT32                         Height;
  UINTN                          X;
  UINTN                          Y;
  UINTN                          Row;
  UINTN                          SpanIndex;
  UINTN                          SpanEnd;
  UINTN                          Pos;
  UINTN                          Length;
  UINTN                          Count;

  if ((Ui == NULL) || (Ui->Mode != UniXNUUiGraphics) || (Ui->Gop == NULL)) {
    return EFI_DEVICE_ERROR;
  }

  Gop = Ui->Gop;
  if ((Gop->Mode == NULL) || (Gop->Mode->Info == NULL) || (Gop->Blt == NULL)) {
    return EFI_DEVICE_ERROR;
  }

  Width  = Gop->Mode->Info->HorizontalResolution;
  Height = Gop->Mode->Info->VerticalResolution;
  if ((Width < (UINT32)RAINBOW_SPLASH_WIDTH) || (Height < (UINT32)RAINBOW_SPLASH_HEIGHT)) {
    return EFI_UNSUPPORTED;
  }

  if ((Width != Ui->Width) || (Height != Ui->Height) || !UniXNUSplashDataValid ()) {
    return EFI_DEVICE_ERROR;
  }

  X = ((UINTN)Width - RAINBOW_SPLASH_WIDTH) / 2;
  Y = ((UINTN)Height - RAINBOW_SPLASH_HEIGHT) / 2;
  ZeroMem (&Black, sizeof (Black));
  Status = Gop->Blt (Gop, &Black, EfiBltVideoFill, 0, 0, 0, 0, Width, Height, 0);
  if (EFI_ERROR (Status)) {
    return Status;
  }

  Count  = RAINBOW_SPLASH_WIDTH;
  Buffer = AllocatePool (Count * sizeof (*Buffer));
  if (Buffer == NULL) {
    return EFI_OUT_OF_RESOURCES;
  }
''';

SPLASH_C += r'''
  for (Row = 0; Row < RAINBOW_SPLASH_HEIGHT; Row++) {
    SpanIndex = mRainbowSplashRows[Row];
    SpanEnd   = mRainbowSplashRows[Row + 1];
    if (SpanIndex == SpanEnd) {
      continue;
    }

    ZeroMem (Buffer, Count * sizeof (*Buffer));
    Pos = 0;
    for ( ; SpanIndex < SpanEnd; SpanIndex++) {
      Span = &mRainbowSplashSpans[SpanIndex];
      Pos += (UINTN)Span->Skip;
      for (Length = 0; Length < (UINTN)Span->Length; Length++) {
        Buffer[Pos + Length].Blue     = (UINT8)(Span->Pixel);
        Buffer[Pos + Length].Green    = (UINT8)(Span->Pixel >> 8);
        Buffer[Pos + Length].Red      = (UINT8)(Span->Pixel >> 16);
        Buffer[Pos + Length].Reserved = 0;
      }

      Pos += (UINTN)Span->Length;
    }

    Status = Gop->Blt (
                    Gop,
                    Buffer,
                    EfiBltBufferToVideo,
                    0,
                    0,
                    X,
                    Y + Row,
                    RAINBOW_SPLASH_WIDTH,
                    1,
                    0
                    );
    if (EFI_ERROR (Status)) {
      FreePool (Buffer);
      return Status;
    }
  }

  FreePool (Buffer);
  return EFI_SUCCESS;
}
''';

SPLASH_C += r'''
STATIC
BOOLEAN
UniXNUSplashHasDataReset (
  IN CONST CHAR16  *Args
  )
{
  STATIC CONST CHAR16  Token[] = L"data-reset=";
  UINTN                Index;
  UINTN                Match;

  if (Args == NULL) {
    return FALSE;
  }

  for (Index = 0; Args[Index] != L'\0'; Index++) {
    for (Match = 0; Token[Match] != L'\0'; Match++) {
      if (Args[Index + Match] != Token[Match]) {
        break;
      }
    }

    if (Token[Match] == L'\0') {
      return TRUE;
    }
  }

  return FALSE;
}

STATIC
BOOLEAN
UniXNUSplashEligible (
  IN UNIXNU_UI      *Ui,
  IN UNIXNU_CONFIG  *Config,
  IN BOOLEAN        Countdown
  )
{
  UNIXNU_ENTRY  *Entry;

  if (!Countdown || (Ui == NULL) || (Config == NULL) || (Config->Entries == NULL)) {
    return FALSE;
  }

  if ((Config->Timeout <= 0) || (Config->EntryCount == 0) || (Config->DefaultIndex >= Config->EntryCount)) {
    return FALSE;
  }

  if (!Ui->SplashAllowed || (Ui->Mode != UniXNUUiGraphics) || (Ui->Gop == NULL)) {
    return FALSE;
  }

  if ((Config->Error[0] != '\0') || (Config->Notice[0] != '\0') || Config->KextConfigError ||
      (Ui->Notice[0] != L'\0'))
  {
    return FALSE;
  }

  if ((gST == NULL) || (gBS == NULL) || (gST->ConIn == NULL) ||
      (gST->ConIn->ReadKeyStroke == NULL) || (gST->ConIn->WaitForKey == NULL))
  {
    return FALSE;
  }
''';

SPLASH_C += r'''
  Entry = &Config->Entries[Config->DefaultIndex];
  if ((Entry->Type != UniXNUEntryXnu) || (Entry->Id == NULL) || (Entry->Title == NULL) ||
      (AsciiStrCmp (Entry->Id, "xnu") != 0) || (StrCmp (Entry->Title, L"Boot") != 0))
  {
    return FALSE;
  }

  if ((Entry->Confirm != NULL) || (Entry->ConfirmTitles != NULL) || (Entry->ConfirmArgs != NULL) ||
      (Entry->ConfirmCount != 0) || Entry->KextConfigError || (Entry->Volume == NULL) ||
      (Entry->Path == NULL) || (Entry->Path[0] == L'\0') || UniXNUSplashHasDataReset (Entry->Args))
  {
    return FALSE;
  }

  return TRUE;
}

STATIC
BOOLEAN
UniXNUSplashCancelKey (
  IN CONST EFI_INPUT_KEY  *Key
  )
{
  return (BOOLEAN)((Key->ScanCode == SCAN_UP) || (Key->ScanCode == SCAN_DOWN) ||
                   (Key->UnicodeChar == RAINBOW_SPLASH_CHAR_ESC));
}

STATIC
VOID
UniXNUSplashDrainInput (
  IN EFI_SIMPLE_TEXT_INPUT_PROTOCOL  *ConIn
  )
{
  EFI_INPUT_KEY  Key;
  UINTN          Count;

  for (Count = 0; Count < RAINBOW_SPLASH_DRAIN_MAX; Count++) {
    if (EFI_ERROR (ConIn->ReadKeyStroke (ConIn, &Key))) {
      break;
    }
  }
}

STATIC
UNIXNU_SPLASH_RESULT
UniXNUSplashShow (
  IN UNIXNU_UI      *Ui,
  IN UNIXNU_CONFIG  *Config,
  IN BOOLEAN        Countdown
  )
{
  EFI_SIMPLE_TEXT_INPUT_PROTOCOL  *ConIn;
  EFI_INPUT_KEY                   Key;
  EFI_STATUS                      Status;
  UINTN                           Elapsed;
  UINTN                           Count;

  if (!UniXNUSplashEligible (Ui, Config, Countdown)) {
    return UniXNUSplashFallback;
  }

  Status = UniXNUSplashDraw (Ui);
  if (EFI_ERROR (Status)) {
    return UniXNUSplashFallback;
  }

  ConIn = gST->ConIn;
  for (Elapsed = 0; ; Elapsed += RAINBOW_SPLASH_POLL_MS) {
    for (Count = 0; Count < RAINBOW_SPLASH_DRAIN_MAX; Count++) {
      Status = ConIn->ReadKeyStroke (ConIn, &Key);
      if (Status == EFI_NOT_READY) {
        break;
      }

      if (EFI_ERROR (Status)) {
        return UniXNUSplashFallback;
      }

      if (UniXNUSplashCancelKey (&Key)) {
        UniXNUSplashDrainInput (ConIn);
        return UniXNUSplashMenu;
      }
    }

    if (Elapsed >= RAINBOW_SPLASH_HOLD_MS) {
      break;
    }

    gBS->Stall (RAINBOW_SPLASH_POLL_MS * 1000);
  }

  return UniXNUSplashBoot;
}
''';


def patch_menu(text):
    text = replace_once(
        text,
        '#include "Internal.h"\n\n#define TICK_MS             100',
        '#include "Internal.h"\n#include "RainbowSplash.h"\n\n#define TICK_MS             100',
        "Menu.c include",
    )
    old = """//
// Physical input = a SimpleTextIn instance that sits on a device path; the
// ConSplitter's virtual handle has none.
//
STATIC
UINTN
CountInputDevices ("""
    return_new = SPLASH_C + "\n" + old
    text = replace_once(text, old, return_new, "Menu.c splash insertion")

    old = """  INTN           LastShownSecond;
  UINTN          Count;

  Count    = Config->EntryCount;"""
    new = """  INTN           LastShownSecond;
  UINTN          Count;
  BOOLEAN        SplashPaused;
  UNIXNU_SPLASH_RESULT  Splash;

  Splash = UniXNUSplashShow (Ui, Config, Countdown);
  if (Splash == UniXNUSplashBoot) {
    UniXNULog ("menu: splash done, booting default %u", (UINT32)Config->DefaultIndex);
    return Config->DefaultIndex;
  }

  SplashPaused = (Splash == UniXNUSplashMenu);
  Count    = Config->EntryCount;"""
    text = replace_once(text, old, new, "Menu.c splash entry")

    old = """  if (!Countdown) {
    RemainingMs = HasInput ? -1 : (INTN)Config->FallbackTimeout * 1000;
  } else if (Config->Timeout < 0) {"""
    new = """  if (!Countdown) {
    RemainingMs = HasInput ? -1 : (INTN)Config->FallbackTimeout * 1000;
  } else if (SplashPaused) {
    RemainingMs = -1;
  } else if (Config->Timeout < 0) {"""
    text = replace_once(text, old, new, "Menu.c paused countdown")
    return replace_once(text, "  UserActive      = FALSE;", "  UserActive      = SplashPaused;", "Menu.c paused rotation")


def apply(uni_root, uefi_root, darwin_root):
    uni_lib = uni_root / "package" / "UniXNUPkg" / "Library" / "UniXNULib"
    uefi_pkg = uefi_root / "Platforms" / "Xiaomi" / "shengPkg" / "Drivers"
    jobs = [
        (uni_lib / "Internal.h", patch_internal, "UniXNULib/Internal.h"),
        (uni_lib / "Main.c", patch_main, "UniXNULib/Main.c"),
        (uni_lib / "Menu.c", patch_menu, "UniXNULib/Menu.c"),
        (
            uefi_root / "Silicon" / "Silicium" / "SiliciumPkg" / "Library"
            / "FrameBufferSerialPortLib" / "FrameBufferSerialPortLib.c",
            patch_framebuffer_log,
            "FrameBufferSerialPortLib.c",
        ),
        (
            uefi_pkg / "ShengGopLogDxe" / "ShengGopLogDxe.c",
            patch_gop_log,
            "ShengGopLogDxe.c",
        ),
        (
            darwin_root / "DarwinBootPkg" / "Driver" / "DarwinBoot.c",
            patch_darwin,
            "DarwinBoot.c",
        ),
    ]

    header_src = HERE / HEADER_NAME
    header = read_source(header_src)
    try:
        header.encode("ascii")
    except UnicodeEncodeError as exc:
        raise PatchError(f"header is not ASCII: {exc}") from exc

    header_dst = uni_lib / HEADER_NAME
    if header_dst.exists() and read_source(header_dst) != header:
        raise PatchError(f"refusing to overwrite different {header_dst}")

    patched = []
    for path, func, label in jobs:
        source = read_source(path)
        result = func(source)
        if '\x00' in result:
            raise PatchError(f'{label}: NUL byte')
        if result == source:
            raise PatchError(f"{label}: patch produced no change")
        patched.append((path, label, result))

    header_dst.write_bytes(header.encode("utf-8"))
    written = [header_dst.relative_to(uni_root).as_posix()]
    for path, label, result in patched:
        path.write_bytes(result.encode("utf-8"))
        written.append(label)
    return written


def main(argv):
    if len(argv) != 4:
        sys.stderr.write(
            "usage: python3 apply_splash.py <UniXNU-root> <uefi-sheng-root> <DarwinBoot-root>\n"
        )
        return 2
    roots = [Path(argv[1]), Path(argv[2]), Path(argv[3])]
    for root in roots:
        if not root.is_dir():
            sys.stderr.write(f"apply_splash: not a directory: {root}\n")
            return 2
    try:
        written = apply(roots[0], roots[1], roots[2])
    except (PatchError, OSError) as exc:
        sys.stderr.write(f"apply_splash: {exc}\n")
        return 1
    for item in written:
        sys.stdout.write(f"patched {item}\n")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
