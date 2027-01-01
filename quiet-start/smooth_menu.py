#!/usr/bin/env python3
# Replace the fixed UniXNUSplashDraw body in Menu.c with one-buffer drawing.

from pathlib import Path
import re
import sys


ORIGINAL_BLOCK = '''STATIC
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
'''


REPLACED_BLOCK = '''STATIC
EFI_STATUS
UniXNUSplashDraw (
  IN UNIXNU_UI  *Ui
  )
{
  EFI_GRAPHICS_OUTPUT_PROTOCOL   *Gop;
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

  if ((RAINBOW_SPLASH_WIDTH != 168) || (RAINBOW_SPLASH_HEIGHT != 206)) {
    return EFI_DEVICE_ERROR;
  }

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

  if (((UINTN)RAINBOW_SPLASH_WIDTH > MAX_UINTN / (UINTN)RAINBOW_SPLASH_HEIGHT) ||
      ((UINTN)RAINBOW_SPLASH_WIDTH * (UINTN)RAINBOW_SPLASH_HEIGHT > MAX_UINTN / sizeof (*Buffer)))
  {
    return EFI_OUT_OF_RESOURCES;
  }

  Count  = (UINTN)RAINBOW_SPLASH_WIDTH * (UINTN)RAINBOW_SPLASH_HEIGHT;
  Buffer = AllocatePool (Count * sizeof (*Buffer));
  if (Buffer == NULL) {
    return EFI_OUT_OF_RESOURCES;
  }

  ZeroMem (Buffer, Count * sizeof (*Buffer));
  for (Row = 0; Row < RAINBOW_SPLASH_HEIGHT; Row++) {
    SpanIndex = mRainbowSplashRows[Row];
    SpanEnd   = mRainbowSplashRows[Row + 1];
    Pos       = Row * (UINTN)RAINBOW_SPLASH_WIDTH;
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
  }

  Status = Gop->Blt (
                  Gop,
                  Buffer,
                  EfiBltBufferToVideo,
                  0,
                  0,
                  X,
                  Y,
                  RAINBOW_SPLASH_WIDTH,
                  RAINBOW_SPLASH_HEIGHT,
                  0
                  );
  if (EFI_ERROR (Status)) {
    FreePool (Buffer);
    return Status;
  }

  FreePool (Buffer);
  return EFI_SUCCESS;
}
'''


def fail(message):
    print('smooth_menu: ' + message + '; refusing to modify', file=sys.stderr)
    return 1


def main(argv):
    if len(argv) != 2:
        print('Usage: python3 smooth_menu.py <Menu.c>', file=sys.stderr)
        return 2

    target = Path(argv[1])
    try:
        raw = target.read_bytes()
    except OSError as exc:
        print(f'smooth_menu: unable to read {target}: {exc}', file=sys.stderr)
        return 1

    if raw.startswith(b'\xef\xbb\xbf') or b'\r' in raw:
        return fail('target must be LF-only without a BOM')

    old = ORIGINAL_BLOCK.encode('ascii')
    new = REPLACED_BLOCK.encode('ascii')

    if new in raw:
        return fail('UniXNUSplashDraw is already replaced')
    if len(re.findall(rb'(?m)^UniXNUSplashDraw\s*\(', raw)) != 1:
        return fail('expected exactly one UniXNUSplashDraw definition')
    if raw.count(old) != 1:
        return fail('UniXNUSplashDraw does not match the fixed original block')

    start = raw.index(old)
    end = start + len(old)
    updated = raw[:start] + new + raw[end:]

    if updated.count(new) != 1 or old in updated:
        return fail('replacement verification failed')
    if updated[:start] != raw[:start] or updated[start + len(new):] != raw[end:]:
        return fail('replacement escaped UniXNUSplashDraw')

    try:
        target.write_bytes(updated)
    except OSError as exc:
        print(f'smooth_menu: unable to write {target}: {exc}', file=sys.stderr)
        return 1

    print(f'smooth_menu: replaced UniXNUSplashDraw in {target} ({len(updated)} bytes)')
    return 0


if __name__ == '__main__':
    raise SystemExit(main(sys.argv))
