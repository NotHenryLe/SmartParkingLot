FROM texlive/texlive:latest-small
RUN tlmgr install vntex newtx titlesec tcolorbox multirow ieeetran environ trimspaces fontaxes kastrup tools cite collection-fontsrecommended || (tlmgr update --self && tlmgr install vntex newtx titlesec tcolorbox multirow ieeetran environ trimspaces fontaxes kastrup tools cite collection-fontsrecommended)
RUN tlmgr install tikzfill pdfcol listingsutf8 xpatch xstring adjustbox collectbox
