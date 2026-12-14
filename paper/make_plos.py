"""Build the PLOS ONE submission files from paper/draft.md.

    python paper/make_plos.py --template DIR

DIR holds PLOS's LaTeX template, unzipped; download it from
https://journals.plos.org/plosone/s/latex. Writes to paper/build/out/plos/:

  Manuscript.pdf          the manuscript file: captions in place, no figures
  Manuscript.tex, .bib    its source, asked for after acceptance
  Fig1.tif ... Fig4.tif   the figures, 7.5 inches wide at 300 dpi, in Arial
  S1_Appendix.pdf         the Supplementary Information
  S1_Checklist.pdf        the TRIPOD checklists
  Cover_letter.pdf        from paper/cover-letter-plos.md, if that is there
  Form_statements.txt     the text PLOS takes in its form, not in the manuscript

draft.md stays the only source of the text. This script applies PLOS's rules
to it:

  - the Statement of Significance goes, and Related Work joins the Introduction
  - the ethics, AI-use and code statements move into Materials and methods
  - funding, competing interests, author contributions and data availability
    go to the form
  - "Figure 1" becomes "Fig 1"; "Supplementary Table S1" becomes "Table A in
    S1 Appendix", because PLOS numbers the files, not the items inside them

It stops if a declaration in the draft is used nowhere or the abstract is over
300 words. Needs pandoc, pdflatex, bibtex and pdftoppm on the PATH.
"""

import argparse
import re
import shutil
import subprocess
from pathlib import Path

from PIL import Image

import make_submission as ms

OUT = ms.OUT / "plos"
SHORT_TITLE = "Hospital-level certification of answered-case error"
LETTER = dict(zip("12345678", "ABCDEFGH"))
SOFTWARE = ("Analyses ran in Python 3.13.3 with NumPy 2.5.0, SciPy 1.18.0 and "
            "scikit-learn 1.9.0.")
SI_CAPTIONS = r"""\paragraph*{S1 Appendix.}
\label{S1_Appendix}
\textbf{Supplementary methods and results.} Parts A to K: proof of validity;
fixed constants; the secondary mode; the influence cap; simulation detail;
protocol material; post hoc analyses and corrections; extended results;
reproducibility; literature search; reporting checklists. Holds Tables A to H
and Figs A to E.

\paragraph*{S1 Checklist.}
\label{S1_Checklist}
\textbf{Completed TRIPOD+AI, TRIPOD+AI for Abstracts and TRIPOD-Cluster
checklists.}"""


def swap(text, *pairs):
    """Replace each old passage, which must occur exactly once."""
    for old, new in pairs:
        if text.count(old) != 1:
            raise SystemExit(f"[make_plos] {text.count(old)} times in the "
                             f"draft, expected once: {old!r}")
        text = text.replace(old, new)
    return text


def in_appendix(text):
    """'Supplementary Table S1' -> 'Table A in S1 Appendix', and so on."""
    text = re.sub(r"Supplementary (Table|Figure) S(\d)",
                  lambda m: f"{m[1]} {LETTER[m[2]]} in S1 Appendix", text)
    text = text.replace("Supplementary Information, part", "S1 Appendix, part")
    text = re.sub(r"\b[Tt]he supplement\b", "S1 Appendix", text)
    return re.sub(r"\bsupplement(?=[,;)])", "S1 Appendix", text)


def fig(text):
    return re.sub(r"\bFigure(s?) (?=\d|[A-E]\b|S\d)", r"Fig\1 ", text)


def starred(tex):
    """Unnumbered headings, as in the template."""
    return re.sub(r"\\((?:sub)*section)\{(.*)\}\\label\{[^}]*\}", r"\\\1*{\2}",
                  tex)


def to_latex(md):
    tex = starred(ms.pandoc(md))
    tex = re.sub(r"\\citep\{([^}]*)\}",
                 lambda m: "\\cite{%s}" % m[1].replace(" ", ""), tex)
    tex = ms.continue_after_display(tex)
    # line numbers do not reach a paragraph that ends in a bare display
    tex = tex.replace("\\[", "\\begin{linenomath*}\\[").replace(
        "\\]", "\\]\\end{linenomath*}")
    return fig(ms.breakable_paths(tex))


def title_and_legend(block, kind, number):
    m = re.match(rf"\*\*{kind} {number}\.\s*(.*?)\*\*\s*(.*)$",
                 block.split("\n\n")[0], re.S)
    return m[1].strip(), m[2].strip()


def figure_caption(number, block):
    # title and legend together: alone, a legend's "(a)" would start a list
    title, legend = title_and_legend(block, "Figure", number)
    return ("\\begin{figure}[!h]\n\\setcounter{figure}{%d}\n"
            "\\caption{%s}\n\\label{fig%d}\n\\end{figure}"
            % (number - 1, to_latex(f"**{title}** {legend}"), number))


def table(number, block):
    """Title above, the legend and the notes below, as PLOS asks."""
    title, legend = title_and_legend(block, "Table", number)
    paras = block.split("\n\n")[1:]
    rows = ms.longtable_to_tabular(ms.pandoc(paras[0]))
    notes = "\\par ".join(to_latex(p) for p in [legend] + paras[1:])
    return ("\\begin{table}[!ht]\n\\setcounter{table}{%d}\n"
            "\\caption{\\textbf{%s}}\n\\label{table%d}\n"
            "\\footnotesize\n%s\n"
            "\\begin{flushleft}\\footnotesize %s\\end{flushleft}\n\\end{table}"
            % (number - 1, to_latex(title), number, rows, notes))


def manuscript_body(sections):
    """The draft's numbered sections in PLOS's order, floats in place."""
    intro = sections["1 Introduction"].split(ms.BOX_TABLE_TITLE)[0].rstrip()
    intro = swap(intro, ("completed checklists are in a supplementary file",
                         "completed checklists are in S1 Checklist"))
    methods = swap(
        sections["3 Methods"],
        ("## Predictors and missing data",
         "## Ethics statement\n\n" + sections["Ethics statement"] + " "
         + sections["Patient and public involvement"]
         + "\n\n## Predictors and missing data"),
        ("## Statistical reporting", "## Statistical analysis"))
    ai = swap(sections["Declaration of generative AI and AI-assisted "
                       "technologies in the manuscript preparation process"],
              ("The coding use is described in Methods, under software and "
               "AI-assisted code.", "The coding use is described above."),
              ("the published article", "the article"))
    methods += (f" {SOFTWARE}\n\n{sections['Code availability']}"
                f"\n\n## Use of artificial intelligence tools\n\n{ai}")
    body = "\n\n".join([
        "# Introduction", intro, "## Related work", sections["2 Related Work"],
        "# Materials and methods", methods,
        "# Results", sections["4 Results"],
        "# Discussion", sections["5 Discussion"],
        "# Conclusion", sections["6 Conclusion"]])

    figures = ms.parse_float_blocks(sections["Figures"], "Figure")
    tables = ms.parse_float_blocks(sections["Tables"], "Table")
    # a legend may not call out a later figure before the text does
    figures[2] = swap(figures[2], ("held-out pools; compare Figure 4a.",
                                   "held-out pools."))
    paras, floats = body.split("\n\n"), {}
    for kind, blocks, make in (("Figure", figures, figure_caption),
                               ("Table", tables, table)):
        for n in sorted(blocks):
            at = ms.anchor_paragraph(paras, kind, n)
            floats.setdefault(at, []).append(make(n, in_appendix(blocks[n])))
    tex = []
    for i, para in enumerate(paras):
        tex += [para] + floats.get(i, [])
    return to_latex(in_appendix("\n\n".join(tex)))


def manuscript(template, draft, sections, front):
    """PLOS's own preamble, then this paper."""
    head = template.split("\\begin{document}")[0]
    head = swap(head, ("%\\usepackage{setspace} \n%\\doublespacing",
                       "\\usepackage{setspace}\n\\doublespacing"),
                ("\\usepackage{textcomp,marvosym}",
                 "\\usepackage[T1]{fontenc}\n\\usepackage{lmodern}\n"
                 "\\usepackage{textcomp,marvosym}"),
                ("\\usepackage{nameref,hyperref}",
                 "\\usepackage{nameref,hyperref}\n\\hypersetup{hidelinks}"))
    head = re.sub(r"(?s)\\newcommand\{\\lorem\}.*?\\newcommand\{\\ipsum\}"
                  r"\{[^\n]*\n", lambda m: MACROS, head)
    head = "\n".join(l for l in head.splitlines()
                     if not l.lstrip().startswith("%")).strip()
    return "\n\n".join([
        head, "\\begin{document}\n\\vspace*{0.2in}",
        "\\begin{flushleft}\n{\\Large\n\\textbf{%s}\n}\n\\newline\n\\\\\n"
        "%s\\textsuperscript{1*}\n\\\\\n\\bigskip\n\\textbf{1} %s\n\\\\\n"
        "\\bigskip\n* %s\n\\end{flushleft}" % (
            ms.pandoc(front["title"]), front["author"],
            ms.pandoc(front["affiliation"]), front["email"]),
        "\\section*{Abstract}\n" + to_latex(front["abstract"]),
        "\\clearpage\n\\newgeometry{top=0.85in,left=1in,right=1in,"
        "footskip=0.75in}\n\\fancyheadoffset[L]{0in}\n\\fancyfootoffset[L]{0in}"
        "\n\\linenumbers",
        manuscript_body(sections),
        "\\section*{Supporting information}\n\n" + SI_CAPTIONS,
        "\\section*{Acknowledgments}\n\n"
        + to_latex(sections["Acknowledgements"]),
        "\\nolinenumbers\n\n\\bibliography{references}\n\n\\end{document}\n"])


MACROS = r"""\usepackage{booktabs,longtable,calc}
\providecommand{\tightlist}{\setlength{\itemsep}{0pt}\setlength{\parskip}{0pt}}
"""


def appendix(si_md, front):
    """The Supplementary Information as one file, its items lettered."""
    si_md = swap(si_md, ("are supplied as a separate supplementary file",
                         "are supplied as S1 Checklist"),
                 ("## K. Reporting checklists (separate file)",
                  "## K. Reporting checklists (S1 Checklist)"),
                 ("# Figures 2 to 4, S1 to S5, from released data",
                  "# Figs 2 to 4, A to E, from released data"))
    body, parts, figs, tabs = ms.supplement(si_md)
    body = body.replace("\\subsection{", "\\section{")
    body = fig(re.sub(r"\bS([1-8])\b(?! (?:Appendix|Checklist))",
                      lambda m: LETTER[m[1]], fig(body)))
    tex = ms.SI_TEMPLATE
    title = ms.pandoc(front["title"])
    for old, new in (
            # a heading never sits alone at the foot of a page
            ("<<PREAMBLE>>", ms.PREAMBLE + "\n\\usepackage{needspace}\n"
             "\\pretocmd{\\section}{\\needspace{22\\baselineskip}}{}{}"),
            ("<<TITLE_BLOCK>>", ms.TITLE_BLOCK),
            ("Supplementary Information for: <<TITLE>>",
             "S1 Appendix. Supplementary methods and results for: " + title),
            ("<<TITLE>>", title), ("<<AUTHOR>>", front["author"]),
            ("<<AFFIL>>", ms.pandoc(front["affiliation"])),
            ("<<CORRESPONDING>>", front["author"]),
            ("<<EMAIL>>", front["email"]),
            ("<<INVENTORY>>",
             f"This file holds parts {parts[0]} to {parts[-1]}, Tables A to "
             f"{LETTER[str(len(tabs))]} and Figs A to {LETTER[str(len(figs))]}."
             " Tables and figures are lettered in order of first mention in "
             "the article. Tables and figures with a number are in the "
             "article."),
            ("<<SIBODY>>", body),
            ("\\bibliographystyle{unsrtnat}", "\\bibliographystyle{plos2025}")):
        tex = tex.replace(old, new)
    return ms.breakable_paths(tex).replace("{verbatim}", "{lstlisting}")


def form_statements(sections, front):
    """What the form asks for. Plain text, ready to paste."""
    def plain(md):
        r = subprocess.run(["pandoc", "-f", "markdown", "-t", "plain",
                            "--wrap=none"], capture_output=True,
                           input=re.sub(r"\s*\[@[^\]]*\]", "", md).encode())
        return r.stdout.decode("utf-8").replace("\r\n", "\n").strip()
    data = swap(sections["Data availability"],
                ("in the repository named under Code availability",
                 "at https://github.com/Toepatella/certgate and archived at "
                 "Zenodo (doi: 10.5281/zenodo.22148739)"),
                ("part I.", "part I. The author obtained the data this way "
                 "and had no special access; PhysioNet's contact address is "
                 "contact@physionet.org."))
    return "\n\n".join([
        "Text for PLOS ONE's submission form. It does not go in the "
        "manuscript file.",
        "FULL TITLE\n" + front["title"], "SHORT TITLE\n" + SHORT_TITLE,
        "ABSTRACT\n" + plain(front["abstract"]),
        "FINANCIAL DISCLOSURE\nThe author(s) received no specific funding for "
        "this work.",
        "COMPETING INTERESTS\nThe author has declared that no competing "
        "interests exist.",
        "DATA AVAILABILITY\n" + plain(in_appendix(data)),
        "ETHICS STATEMENT\n" + plain(in_appendix(sections["Ethics statement"])),
        "AUTHOR CONTRIBUTIONS\n"
        + plain(sections["CRediT authorship contribution statement"]),
    ]) + "\n"


USED = {"CRediT authorship contribution statement",
        "Declaration of competing interest", "Funding", "Ethics statement",
        "Registration",   # says what Methods says under data source and protocol
        "Patient and public involvement", "Data availability",
        "Code availability", "Acknowledgements",
        "Declaration of generative AI and AI-assisted technologies in the "
        "manuscript preparation process"}


# Where the checklists' locations are in the PLOS version, in this order.
PLACES = [("Statement of Significance; ", ""), ("Related Work", "Related work"),
          ("Statistical reporting", "Statistical analysis"),
          ("Registration (stated as not registered)",
           "Data source and protocol (stated as not registered)"),
          ("Registration; ", ""),
          ("Code availability", "Software and AI-assisted code"),
          ("Data availability", "Data availability statement"),
          ("Declaration of competing interest", "Competing interests statement"),
          ("Patient and public involvement", "Ethics statement")]


def checklist(folder):
    """The TRIPOD checklists, with this version's section names."""
    md = ms.strip_comments(
        (ms.PAPER / "reporting-checklists.md").read_text(encoding="utf-8"))
    md = swap(md, ("Parts, and tables and figures whose numbers begin with S, "
                   "are in the Supplement.",
                   "Parts, and tables and figures with a letter, are in S1 "
                   "Appendix. Funding, competing interests and data "
                   "availability are in the submission form."),
              ("and its Supplement,", "and its S1 Appendix,"))
    rows = md.splitlines()
    for i, row in enumerate(rows):
        cells = row.split("|")
        if len(cells) > 5:
            where = re.sub(r"\b[1-6](?:\.\d+)? (?=[A-Z])", "", cells[3])
            for old, new in PLACES:
                where = where.replace(old, new)
            cells[3] = " " + "; ".join(dict.fromkeys(
                w.strip() for w in where.split(";"))) + " "
            rows[i] = "|".join(cells)
    md = fig(re.sub(r"\bS([1-8])\b(?! Appendix)", lambda m: LETTER[m[1]],
                    "\n".join(rows)))
    to_pdf(md, folder / "S1_Checklist.pdf", "geometry:landscape,margin=1.8cm",
           "fontsize=10pt",
           "header-includes=\\renewcommand{\\arraystretch}{1.25}")


def to_pdf(md, target, *variables):
    options = [x for v in ("papersize=letter",) + variables for x in ("-V", v)]
    subprocess.run(["pandoc", "-f", "markdown", "-o", target,
                    "--pdf-engine=pdflatex"] + options,
                   input=md.encode("utf-8"), check=True)


def tiff(pdf, target):
    """One-page PDF -> TIFF at PLOS's full width, 2250 pixels at 300 dpi."""
    def page(dpi):
        root = target.with_suffix("")
        subprocess.run(["pdftoppm", "-r", f"{dpi:.4f}", pdf, root], check=True)
        ppm, = target.parent.glob(root.name + "-*.ppm")
        with Image.open(ppm) as opened:
            image = opened.convert("RGB")
        ppm.unlink()
        return image
    image = page(72 * 2250 / page(72).width)
    if image.height > 2625:
        raise SystemExit(f"[make_plos] {target.name} is too tall for PLOS")
    image.save(target, compression="tiff_lzw", dpi=(300, 300))


def main():
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--template", required=True, type=Path,
                    help="folder with PLOS's unzipped LaTeX template")
    template = ap.parse_args().template.resolve()

    draft = ms.strip_comments(
        (ms.PAPER / "draft.md").read_text(encoding="utf-8"))
    if "[[TBC" in draft:
        raise SystemExit("[make_plos] an author blank remains in draft.md")
    sections = dict(ms.split_sections(draft))
    unused = [n for n in ms.DECLARATIONS if n not in USED]
    if unused:
        raise SystemExit(f"[make_plos] declaration(s) with no place: {unused}")
    front = ms.front_matter(draft)
    words = len(front["abstract"].split())
    if words > 300 or len(front["title"]) > 250 or len(SHORT_TITLE) > 100:
        raise SystemExit(f"[make_plos] over a PLOS limit (abstract {words})")

    work = OUT / "work"
    shutil.rmtree(OUT, ignore_errors=True)
    (work / "figs").mkdir(parents=True)
    shutil.copy(next(template.rglob("plos2025.bst")), work)
    shutil.copy(ms.PAPER / "references.bib", work)
    source = next(template.rglob("plos_latex_template.tex"))
    (work / "Manuscript.tex").write_text(
        manuscript(source.read_text(encoding="utf-8"), draft, sections, front),
        encoding="utf-8", newline="\n")
    (work / "S1_Appendix.tex").write_text(
        appendix(sections["Supplementary Information"], front),
        encoding="utf-8", newline="\n")
    ms.draw_figures(work / "figs", font="Arial")
    unresolved = sum(ms.compile_tex(work, base)[0]
                     for base in ("Manuscript", "S1_Appendix"))
    checklist(work)
    for n, name in ms.FIGURE_MAP.items():
        tiff(work / "figs" / name, OUT / f"Fig{n}.tif")
    for name in ("Manuscript.pdf", "Manuscript.tex", "references.bib",
                 "S1_Appendix.pdf", "S1_Checklist.pdf"):
        shutil.copy(work / name, OUT)
    letter = ms.PAPER / "cover-letter-plos.md"
    if letter.exists():
        to_pdf(letter.read_text(encoding="utf-8"), OUT / "Cover_letter.pdf",
               "geometry:margin=1in", "fontsize=10pt", "pagestyle=empty",
               "colorlinks=false")
    (OUT / "Form_statements.txt").write_text(
        form_statements(sections, front), encoding="utf-8")
    print(f"[make_plos] abstract {words} words; wrote {OUT}")
    if unresolved:
        raise SystemExit("[make_plos] unresolved references")


if __name__ == "__main__":
    main()
