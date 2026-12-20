"""Legger inn ikon og app-modus i index.html (kjøres etter hver oppdatering)."""
import sys
p = sys.argv[1]
html = open(p, encoding="utf-8").read()
tags = ('<link rel="manifest" href="manifest.webmanifest">'
        '<link rel="apple-touch-icon" href="apple-touch-icon.png">'
        '<link rel="icon" href="icon-192.png">'
        '<meta name="apple-mobile-web-app-capable" content="yes">'
        '<meta name="mobile-web-app-capable" content="yes">'
        '<meta name="apple-mobile-web-app-status-bar-style" content="black-translucent">'
        '<meta name="apple-mobile-web-app-title" content="Hockey">'
        '<meta name="theme-color" content="#0D1C38">')
if 'rel="manifest"' not in html:
    html = html.replace("</head>", tags + "</head>", 1)
    open(p, "w", encoding="utf-8").write(html)
