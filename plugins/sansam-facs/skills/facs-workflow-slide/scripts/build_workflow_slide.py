#!/usr/bin/env python3
"""Build the one-slide experiment workflow deck (.pptx) from a JSON spec.

Standard library only: no python-pptx, so it runs on any lab Mac. The slide
layout is fixed (see the skill's "Slide style"); only the text and the image
change between experiments.

Spec (JSON):

    {
      "title":    "MYB6 B3 · siMYBL1 (48 h) + degron EdU experiment",
      "subtitle": "Exp_20260826_1 · 26-Aug-2026 · CytoFLEX · ...",
      "details":  ["Auxin 500 µM · dTAG-V1 500 nM · ...",
                   "Gating (FlowJo): Single Cells → G1, S (EdU+), G2/M"],
      "source":   "Source: FlowJo canvas note + sample names. ...",
      "image":    "/path/to/biorender_preview.jpg",
      "crop":     {"top": 0.0, "bottom": 0.0}      # optional, fractions
    }

    python3 build_workflow_slide.py spec.json out.pptx [--force]
"""
from __future__ import annotations

import argparse
import json
import os
import struct
import sys
import zipfile
from xml.sax.saxutils import escape

W, H, EMU = 12192000, 6858000, 914400  # 13.333 x 7.5 in (16:9)
FONT = "Arial"
INK, MUTED, FAINT = "1F2937", "4B5563", "6B7280"


def image_size(path: str) -> tuple[int, int, str]:
    with open(path, "rb") as f:
        head = f.read(26)
        if head[:8] == b"\x89PNG\r\n\x1a\n":
            w, h = struct.unpack(">II", head[16:24])
            return w, h, "png"
        if head[:2] != b"\xff\xd8":
            sys.exit(f"Unsupported image (need JPEG or PNG): {path}")
        f.seek(2)
        while True:
            marker, = struct.unpack(">H", f.read(2))
            size, = struct.unpack(">H", f.read(2))
            if 0xFFC0 <= marker <= 0xFFCF and marker not in (0xFFC4, 0xFFC8, 0xFFCC):
                f.read(1)
                h, w = struct.unpack(">HH", f.read(4))
                return w, h, "jpeg"
            f.seek(size - 2, 1)


def textbox(id_, name, x, y, cx, cy, paras):
    ps = "".join(
        f'<a:p><a:r><a:rPr lang="en-US" sz="{sz}" b="{int(bold)}" dirty="0">'
        f'<a:solidFill><a:srgbClr val="{color}"/></a:solidFill><a:latin typeface="{FONT}"/></a:rPr>'
        f"<a:t>{escape(text)}</a:t></a:r></a:p>"
        for text, sz, bold, color in paras
    )
    return (
        f'<p:sp><p:nvSpPr><p:cNvPr id="{id_}" name="{name}"/><p:cNvSpPr txBox="1"/><p:nvPr/></p:nvSpPr>'
        f'<p:spPr><a:xfrm><a:off x="{x}" y="{y}"/><a:ext cx="{cx}" cy="{cy}"/></a:xfrm>'
        f'<a:prstGeom prst="rect"><a:avLst/></a:prstGeom><a:noFill/></p:spPr>'
        f'<p:txBody><a:bodyPr wrap="square" lIns="0" rIns="0" anchor="t"><a:normAutofit/></a:bodyPr>'
        f"<a:lstStyle/>{ps}</p:txBody></p:sp>"
    )


def build(spec: dict, out: str) -> None:
    img = spec["image"]
    iw, ih, ext = image_size(img)
    crop = spec.get("crop") or {}
    t, b = float(crop.get("top", 0)), float(crop.get("bottom", 0))
    vis_h = ih * (1 - t - b)

    margin = int(0.5 * EMU)
    shapes = textbox(2, "Title", margin, int(0.35 * EMU), W - 2 * margin, int(0.6 * EMU),
                     [(spec["title"], 2800, True, INK)])
    shapes += textbox(3, "Subtitle", margin, int(0.95 * EMU), W - 2 * margin, int(0.45 * EMU),
                      [(spec.get("subtitle", ""), 1500, False, MUTED)])

    # Figure: as large as fits between the subtitle and the notes, centred.
    top, max_h, max_w = int(1.45 * EMU), int(4.55 * EMU), W - int(0.7 * EMU)
    pcy = max_h
    pcx = int(pcy * iw / vis_h)
    if pcx > max_w:
        pcx = max_w
        pcy = int(pcx * vis_h / iw)
    px = (W - pcx) // 2
    src = f'<a:srcRect t="{int(t * 100000)}" b="{int(b * 100000)}"/>' if (t or b) else ""
    shapes += (
        '<p:pic><p:nvPicPr><p:cNvPr id="4" name="Workflow (BioRender)"/><p:cNvPicPr>'
        '<a:picLocks noChangeAspect="1"/></p:cNvPicPr><p:nvPr/></p:nvPicPr>'
        f'<p:blipFill><a:blip r:embed="rId2"/>{src}<a:stretch><a:fillRect/></a:stretch></p:blipFill>'
        f'<p:spPr><a:xfrm><a:off x="{px}" y="{top}"/><a:ext cx="{pcx}" cy="{pcy}"/></a:xfrm>'
        '<a:prstGeom prst="rect"><a:avLst/></a:prstGeom></p:spPr></p:pic>'
    )

    ny = top + pcy + int(0.12 * EMU)
    paras = [(d, 1200, False, "374151") for d in spec.get("details", [])]
    if spec.get("source"):
        paras.append((spec["source"], 1000, False, FAINT))
    shapes += textbox(5, "Notes", margin, ny, W - 2 * margin, H - ny - int(0.3 * EMU), paras)

    ns = ('xmlns:a="http://schemas.openxmlformats.org/drawingml/2006/main" '
          'xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships" '
          'xmlns:p="http://schemas.openxmlformats.org/presentationml/2006/main"')
    hdr = '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
    tree = '<p:nvGrpSpPr><p:cNvPr id="1" name=""/><p:cNvGrpSpPr/><p:nvPr/></p:nvGrpSpPr><p:grpSpPr/>'
    slide = (f'{hdr}<p:sld {ns}><p:cSld><p:bg><p:bgPr><a:solidFill><a:srgbClr val="FFFFFF"/></a:solidFill>'
             f'<a:effectLst/></p:bgPr></p:bg><p:spTree>{tree}{shapes}</p:spTree></p:cSld>'
             '<p:clrMapOvr><a:masterClrMapping/></p:clrMapOvr></p:sld>')
    clr = "".join(f'<a:{k}><a:srgbClr val="{v}"/></a:{k}>' for k, v in [
        ("dk1", "000000"), ("lt1", "FFFFFF"), ("dk2", INK), ("lt2", "F3F4F6"), ("accent1", "4472C4"),
        ("accent2", "ED7D31"), ("accent3", "A5A5A5"), ("accent4", "FFC000"), ("accent5", "5B9BD5"),
        ("accent6", "70AD47"), ("hlink", "0563C1"), ("folHlink", "954F72")])
    fill3 = '<a:solidFill><a:schemeClr val="phClr"/></a:solidFill>' * 3
    theme = (f'{hdr}<a:theme xmlns:a="http://schemas.openxmlformats.org/drawingml/2006/main" name="Lab">'
             f'<a:themeElements><a:clrScheme name="Lab">{clr}</a:clrScheme>'
             f'<a:fontScheme name="Lab"><a:majorFont><a:latin typeface="{FONT}"/><a:ea typeface=""/><a:cs typeface=""/></a:majorFont>'
             f'<a:minorFont><a:latin typeface="{FONT}"/><a:ea typeface=""/><a:cs typeface=""/></a:minorFont></a:fontScheme>'
             f'<a:fmtScheme name="Lab"><a:fillStyleLst>{fill3}</a:fillStyleLst><a:lnStyleLst>'
             + "".join(f'<a:ln w="{w}"><a:solidFill><a:schemeClr val="phClr"/></a:solidFill></a:ln>' for w in (6350, 12700, 19050))
             + '</a:lnStyleLst><a:effectStyleLst>' + '<a:effectStyle><a:effectLst/></a:effectStyle>' * 3
             + f'</a:effectStyleLst><a:bgFillStyleLst>{fill3}</a:bgFillStyleLst></a:fmtScheme></a:themeElements></a:theme>')
    master = (f'{hdr}<p:sldMaster {ns}><p:cSld><p:spTree>{tree}</p:spTree></p:cSld>'
              '<p:clrMap bg1="lt1" tx1="dk1" bg2="lt2" tx2="dk2" accent1="accent1" accent2="accent2" accent3="accent3" '
              'accent4="accent4" accent5="accent5" accent6="accent6" hlink="hlink" folHlink="folHlink"/>'
              '<p:sldLayoutIdLst><p:sldLayoutId id="2147483649" r:id="rId1"/></p:sldLayoutIdLst></p:sldMaster>')
    layout = (f'{hdr}<p:sldLayout {ns} type="blank"><p:cSld name="Blank"><p:spTree>{tree}</p:spTree></p:cSld>'
              '<p:clrMapOvr><a:masterClrMapping/></p:clrMapOvr></p:sldLayout>')
    pres = (f'{hdr}<p:presentation {ns}><p:sldMasterIdLst><p:sldMasterId id="2147483648" r:id="rId1"/></p:sldMasterIdLst>'
            f'<p:sldIdLst><p:sldId id="256" r:id="rId2"/></p:sldIdLst><p:sldSz cx="{W}" cy="{H}"/>'
            '<p:notesSz cx="6858000" cy="9144000"/></p:presentation>')
    R = "http://schemas.openxmlformats.org/officeDocument/2006/relationships"

    def rels(items):
        return (f'{hdr}<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
                + "".join(f'<Relationship Id="{i}" Type="{R}/{t}" Target="{g}"/>' for i, t, g in items)
                + "</Relationships>")

    pml = "application/vnd.openxmlformats-officedocument.presentationml"
    ct = (f'{hdr}<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">'
          '<Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/>'
          '<Default Extension="xml" ContentType="application/xml"/>'
          f'<Default Extension="{ext}" ContentType="image/{ext}"/>'
          f'<Override PartName="/ppt/presentation.xml" ContentType="{pml}.presentation.main+xml"/>'
          f'<Override PartName="/ppt/slideMasters/slideMaster1.xml" ContentType="{pml}.slideMaster+xml"/>'
          f'<Override PartName="/ppt/slideLayouts/slideLayout1.xml" ContentType="{pml}.slideLayout+xml"/>'
          f'<Override PartName="/ppt/slides/slide1.xml" ContentType="{pml}.slide+xml"/>'
          '<Override PartName="/ppt/theme/theme1.xml" ContentType="application/vnd.openxmlformats-officedocument.theme+xml"/>'
          "</Types>")
    with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as z:
        z.writestr("[Content_Types].xml", ct)
        z.writestr("_rels/.rels", rels([("rId1", "officeDocument", "ppt/presentation.xml")]))
        z.writestr("ppt/presentation.xml", pres)
        z.writestr("ppt/_rels/presentation.xml.rels", rels([
            ("rId1", "slideMaster", "slideMasters/slideMaster1.xml"),
            ("rId2", "slide", "slides/slide1.xml"), ("rId3", "theme", "theme/theme1.xml")]))
        z.writestr("ppt/slideMasters/slideMaster1.xml", master)
        z.writestr("ppt/slideMasters/_rels/slideMaster1.xml.rels", rels([
            ("rId1", "slideLayout", "../slideLayouts/slideLayout1.xml"), ("rId2", "theme", "../theme/theme1.xml")]))
        z.writestr("ppt/slideLayouts/slideLayout1.xml", layout)
        z.writestr("ppt/slideLayouts/_rels/slideLayout1.xml.rels",
                   rels([("rId1", "slideMaster", "../slideMasters/slideMaster1.xml")]))
        z.writestr("ppt/slides/slide1.xml", slide)
        z.writestr("ppt/slides/_rels/slide1.xml.rels", rels([
            ("rId1", "slideLayout", "../slideLayouts/slideLayout1.xml"), ("rId2", "image", f"../media/image1.{ext}")]))
        z.writestr("ppt/theme/theme1.xml", theme)
        z.write(img, f"ppt/media/image1.{ext}")


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("spec")
    ap.add_argument("out")
    ap.add_argument("--force", action="store_true", help="overwrite an existing slide")
    a = ap.parse_args()
    if os.path.exists(a.out) and not a.force:
        sys.exit(f"{a.out} exists; pass --force to replace it.")
    spec = json.load(open(a.spec, encoding="utf-8"))
    build(spec, a.out)
    # Self-check: every part must be well-formed XML.
    import xml.dom.minidom
    with zipfile.ZipFile(a.out) as z:
        for n in z.namelist():
            if n.endswith((".xml", ".rels")):
                xml.dom.minidom.parseString(z.read(n))
    print(f"Wrote {a.out}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
