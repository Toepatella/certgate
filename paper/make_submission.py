"""Build the manuscript package from paper/draft.md.

Reads the canonical manuscript source: paper/draft.md (pandoc markdown, with
citations as [@key]) and paper/references.bib. Emits a plain article-class
LaTeX project under paper/build/out/tex/ (main.tex, si.tex, preprint.tex,
references.bib, figs/) and compiles it to, under paper/build/out/:

  CertGate_manuscript.pdf  the submission typescript
  CertGate_SI.pdf          the Supplementary Information, a separate file
  CertGate_preprint.pdf    article, references and supplement in one file, set
                           for reading: the copy to send to people
  CertGate_figures.zip     every figure as a separate file (Fig1.pdf, ...)

The layout is one profile, held in the three templates below, and it names no
venue: 12 pt, double spacing, line numbers, numbered sections, a structured
abstract with keywords, numbered references in square brackets in order of
first citation (natbib with unsrtnat), each back-matter statement under its
own heading, and the declaration on AI use directly before the references.
The class and the bibliography style are stock LaTeX, so nothing is
vendored. A journal with other rules means editing the templates and the
DECLARATIONS list, nothing else.

draft.md stays untouched. This script only performs, mechanically, the
relocations a typescript requires:

  - HTML comments (<!-- ... -->) are editorial markers; they are stripped
    before conversion and never reach a PDF
  - figures and tables move from their end-of-draft caption sections to
    their first in-text callout, wherever that is
  - manual numbers on the top-level headings are stripped, so LaTeX
    renumbers identically
  - the back-matter sections are emitted in the order of DECLARATIONS
  - the References placeholder is replaced by bibtex over unsrtnat.bst

Float numbers are forced to the draft's own via \\setcounter before every
caption. The prose cites those numbers textually ("Table 2", "Figure 4a"), so LaTeX must not renumber them. Supplementary floats carry
hand-set labels (Table S1, Figure S1) and stay where the supplement puts
them. A float called out but not captioned, or captioned but never called
out, stops the build.

Figure 1 is the procedure schematic, compiled from figures-src/pipeline.tex.
The other figures are drawn by figures-src/render_figures.py.

Requires pandoc and a MiKTeX/TeX Live pdflatex + bibtex on PATH.
Usage: python paper/make_submission.py [--no-compile] [--strict]
                                       [--max-overfull-main N]
                                       [--max-overfull-si N]

--strict is the release gate: an author blank ([[TBC:...]]) or note, a missing
declaration section, an unresolved citation or an
Overfull count over the given budget each become a failure instead of a
printed warning. The build still runs to the end, so that every failure is
listed, and then exits non-zero.
"""

import argparse
import datetime
import re
import shutil
import subprocess
import sys
import zipfile
from pathlib import Path

PAPER = Path(__file__).resolve().parent
ROOT = PAPER.parent
OUT = PAPER / "build" / "out"
BUILD = OUT / "tex"
PDF_NAME = "CertGate_manuscript.pdf"
SI_PDF_NAME = "CertGate_SI.pdf"
PREPRINT_PDF_NAME = "CertGate_preprint.pdf"

# The canonical figure map (also documented in README.md). Figure 1 is the
# procedure schematic, compiled from figures-src/pipeline.tex. Every other
# figure is drawn at print size by figures-src/render_figures.py from the
# released data files, which it reads and never writes; it stops if a value
# the paper quotes does not match. The supplementary figures are numbered in
# order of first mention in the main text.
FIGURE_MAP = {1: "pipeline.pdf", 2: "Fig2.pdf", 3: "Fig3.pdf", 4: "Fig4.pdf"}
SI_FIGURE_MAP = {f"S{i}": f"FigS{i}.pdf" for i in range(1, 6)}


# The back-matter sections, in the order the draft has them and the PDF
# prints them: every '# ' heading after the Supplementary Information except
# the BACK_MATTER_OTHER blocks. The declaration on AI use comes last, so it
# sits directly before the references. main() refuses to build when the
# draft has a heading that is not listed here, because a heading missing
# from this list used to vanish from the PDF without a word.
DECLARATIONS = [
    "CRediT authorship contribution statement",
    "Declaration of competing interest",
    "Funding",
    "Ethics statement",
    "Registration",
    "Patient and public involvement",
    "Data availability",
    "Code availability",
    "Acknowledgements",
    "Declaration of generative AI and AI-assisted technologies in the "
    "manuscript preparation process",
]
BACK_MATTER_OTHER = {"Figures", "Tables", "References"}

# An SI table with more than this many pipes on its header row (i.e. more
# than six columns) is set \footnotesize; the rest keep the body size.
SI_WIDE_TABLE_PIPES = 7
# SI tables too wide for the page even at \footnotesize are set landscape
# (rotating's sidewaystable). Table S7 has nine columns, one of them holding
# four confusion counts. The float carries its own caption so the two never
# separate across a page turn.
SI_SIDEWAYS_TABLES = {"S7"}

# Above this many data rows a table will not float on one page, so it is
# emitted as a page-breaking longtable instead. Table 3 has 20 and fits.
LONGTABLE_ROWS = 20

# The unnumbered two-column table the Introduction ends with. Its label
# column is narrow, so the 1:1 column widths pandoc would take from the
# draft's separator row are replaced by 1:3.
BOX_TABLE_TITLE = "**Statement of Significance**"
BOX_TABLE_RULE = "|---|---|"
BOX_TABLE_RULE_SET = "|------|------------------|"


def pandoc(md: str) -> str:
    """markdown -> LaTeX body fragment; [@key] groups become \\citep{...}."""
    r = subprocess.run(
        ["pandoc", "-f", "markdown", "-t", "latex", "--wrap=none", "--natbib"],
        input=md.encode("utf-8"), capture_output=True)
    if r.returncode:
        raise RuntimeError(f"pandoc failed:\n{r.stderr.decode('utf-8')}")
    # pandoc on Windows emits CRLF, which write_text would double into
    # \r\r\n. TeX reads that as a phantom blank line (a \par) and chokes on
    # it inside table specs, so normalize here.
    return r.stdout.decode("utf-8").replace("\r\n", "\n").strip()


def strip_comments(md: str) -> str:
    """Drop the draft's editorial markers, <!-- ... -->, and the blank before.

    They tag where a disclosure lives or leave a note for the author. None
    may reach a PDF.
    """
    return re.sub(r"[ \t]*<!--.*?-->", "", md, flags=re.S)


def breakable_paths(tex: str) -> str:
    """Let a file path set in \\texttt break after '/', '_' or an inner '-'.

    TeX never breaks typewriter text on its own, so a long path in a narrow
    table column runs into the next one.
    """
    def soften(m):
        return "\\texttt{%s}" % re.sub(
            r"(/|\\_|(?<=[A-Za-z0-9])-(?=[A-Za-z0-9]))(?!\\allowbreak)",
            lambda b: b.group(1) + "\\allowbreak ", m.group(1))
    return re.sub(r"\\texttt\{([^{}]*)\}", soften, tex)


def strip_heading_numbers(md: str) -> str:
    """Strip manual heading numbers: '# 1 Introduction' -> '# Introduction'.

    Only the top-level headings carry one. LaTeX renumbers in the same
    order. The draft cites sections by name ("Methods, under the betting
    test"), never by number.
    """
    out = []
    for line in md.splitlines():
        m = re.match(r"^#\s+\d+\s+(.*)$", line)
        out.append(f"# {m.group(1)}" if m else line)
    return "\n".join(out)


def split_sections(draft: str):
    """Split the draft into top-level '# ' sections, preserving order."""
    parts, current_name, current = [], None, []
    for line in draft.splitlines():
        if line.startswith("# "):
            if current_name is not None:
                parts.append((current_name, "\n".join(current).strip()))
            current_name, current = line[2:].strip(), []
        else:
            current.append(line)
    parts.append((current_name, "\n".join(current).strip()))
    return parts


def parse_float_blocks(section_md: str, kind: str):
    """Parse the end-of-draft '# Figures' / '# Tables' sections.

    Returns {number: block_markdown}. A block runs from one '**Kind N.'
    marker to the next.
    """
    blocks, num, buf = {}, None, []
    marker = re.compile(rf"^\*\*{kind} (\d+)\.")
    for para in section_md.split("\n\n"):
        m = marker.match(para.strip())
        if m:
            if num is not None:
                blocks[num] = "\n\n".join(buf).strip()
            num, buf = int(m.group(1)), [para.strip()]
        elif num is not None:
            buf.append(para.strip())
    if num is not None:
        blocks[num] = "\n\n".join(buf).strip()
    return blocks


def caption_latex(caption_md: str, kind: str, number: int) -> str:
    """Turn '**Table 2. Title.** Legend...' into caption-body LaTeX.

    The 'Table 2.' label is dropped. LaTeX re-adds it from the forced counter.
    """
    m = re.match(rf"\*\*{kind} {number}\.\s*(.*?)\*\*\s*(.*)$",
                 caption_md, re.S)
    if not m:
        raise ValueError(f"unparseable {kind} {number} caption")
    title_md, legend_md = m.group(1).strip(), m.group(2).strip()
    return pandoc(f"**{title_md}** {legend_md}")


def extract_longtable(lt: str):
    """The \\begin{longtable}...\\end{longtable} lines from pandoc output.

    Drops the '{\\def\\LTcaptype{none}' wrapper pandoc 3.x adds.
    """
    lines = lt.strip().splitlines()
    start = next(i for i, l in enumerate(lines)
                 if l.lstrip().startswith("\\begin{longtable}"))
    end = next(i for i, l in enumerate(lines)
               if l.lstrip().startswith("\\end{longtable}"))
    return lines[start:end + 1]


def split_longtable_head(lines):
    """Return (colspec, body_start_index) for a pandoc longtable.

    The column spec may span lines, since pandoc 3.x wraps fixed-width specs.
    """
    joined = ""
    for i, line in enumerate(lines):
        joined += line.strip()
        m = re.match(r"\\begin\{longtable\}\[[^\]]*\]\{", joined)
        if m:
            start = m.end() - 1
            depth = 0
            for j in range(start, len(joined)):
                if joined[j] == "{":
                    depth += 1
                elif joined[j] == "}":
                    depth -= 1
                    if depth == 0:
                        return joined[start + 1:j], i + 1
    raise ValueError("could not parse longtable head")


def longtable_to_tabular(lt: str) -> str:
    """Rewrite one pandoc longtable into a plain tabular (float-safe)."""
    lines = extract_longtable(lt)
    spec, body_at = split_longtable_head(lines)
    body = []
    for line in lines[body_at:]:
        s = line.strip()
        if s in ("\\endhead", "\\endfirsthead", "\\endfoot",
                 "\\endlastfoot", "\\end{longtable}"):
            continue
        body.append(line)
    # pandoc puts the \bottomrule ahead of \endlastfoot; move it to the end
    bottom = [i for i, l in enumerate(body)
              if l.strip().startswith("\\bottomrule")]
    if bottom:
        body.append(body.pop(bottom[0]))
    return "\\begin{tabular}{%s}\n%s\n\\end{tabular}" % (spec, "\n".join(body))


def table_float(number: int, block_md: str) -> str:
    """One '# Tables' block -> a LaTeX float (or longtable group).

    The first paragraph is the caption. Paragraphs after the table are its
    footnotes; they are set inside the float, flush left.
    """
    paras = block_md.split("\n\n")
    caption = caption_latex(paras[0], "Table", number)
    segments = paras[1:]
    # a pipe table is a header line, a rule line and one line per data row
    n_rows = sum(p.count("\n") - 1 for p in segments
                 if p.lstrip().startswith("|"))
    size = "\\small" if max(p.count("|") for p in segments
                            if p.lstrip().startswith("|")) <= 7 \
        else "\\footnotesize"

    if n_rows > LONGTABLE_ROWS:
        # Page-breaking form: the caption goes inside the first longtable.
        # Use \begingroup, not a bare '{'. pandoc escapes a brace-opened line
        # into literal \{ text, which silently unbalances the group.
        out = ["\\begingroup" + size,
               "\\setlength{\\LTcapwidth}{\\textwidth}",
               "\\setcounter{table}{%d}" % (number - 1)]
        first = True
        for seg in segments:
            if seg.lstrip().startswith("|"):
                lt_lines = extract_longtable(pandoc(seg))
                if first:
                    cap_at = next(i for i, l in enumerate(lt_lines)
                                  if "\\toprule" in l)
                    lt_lines.insert(cap_at, "\\caption{%s}\\label{tab:%d}\\\\"
                                    % (caption, number))
                    first = False
                out.append("\n".join(lt_lines))
            else:
                out.append(pandoc(seg))
        out.append("\\endgroup")
        return "\n".join(out)

    parts = []
    for seg in segments:
        if seg.lstrip().startswith("|"):
            parts.append(longtable_to_tabular(pandoc(seg)))
        else:
            parts.append("\\par\\smallskip{\\raggedright\\footnotesize "
                         + pandoc(seg) + "\\par}")
    return ("\\begin{table}[!htbp]\n"
            "\\setcounter{table}{%d}\n"
            "\\setlength{\\belowcaptionskip}{6pt}"
            "\\caption{%s}\\label{tab:%d}\n"
            "\\centering %s\n%s\n"
            "\\end{table}" % (number - 1, caption, number, size,
                              "\n".join(parts)))


def figure_float(number: int, block_md: str) -> str:
    caption = caption_latex(block_md.split("\n\n")[0], "Figure", number)
    return ("\\begin{figure}[!htbp]\n"
            "\\setcounter{figure}{%d}\n"
            "\\centering\n"
            "\\includegraphics%s{figs/%s}\n"
            "\\caption{%s}\\label{fig:%d}\n"
            "\\end{figure}"
            % (number - 1, "[width=0.85\\textwidth]" if number == 1 else "",
               FIGURE_MAP[number], caption, number))


SI_TABLE_CAPTION = re.compile(r"^\*\*Table (S\d{1,2})\.\s*(.*?)\*\*\s*(.*)$",
                              re.S)
SI_FIGURE_CAPTION = re.compile(r"^\*\*Figure (S\d{1,2})\.\s*(.*?)\*\*\s*(.*)$",
                               re.S)


def si_table_latex(table_md: str, tag, caption_md) -> str:
    """One SI pipe-table paragraph -> a sized, unwrapped table.

    pandoc wraps each longtable in {\\def\\LTcaptype{none} ...}. The SI
    tables carry no \\caption, so that guard protects nothing here and
    extract_longtable drops it. The caption paragraph (hand-set label) is
    the first row of the first page's table head. Wide tables are set \\footnotesize inside a
    group; a bare '{' would be escaped by the later pandoc pass, hence
    \\begingroup.

    A table in SI_SIDEWAYS_TABLES becomes a landscape float instead, with its
    caption placed above the tabular inside the float.
    """
    pipes = table_md.strip().splitlines()[0].count("|")
    size = "\\footnotesize" if pipes > SI_WIDE_TABLE_PIPES else ""
    m = SI_TABLE_CAPTION.match(caption_md.strip())
    cap = pandoc(f"**{m.group(2).strip()}** {m.group(3).strip()}")
    if tag in SI_SIDEWAYS_TABLES:
        return ("\\begin{sidewaystable}[!htbp]\n"
                "{\\small \\textbf{Table %s.} %s}\n"
                "\\par\\vspace{6pt}\n"
                "\\centering %s\n%s\n"
                "\\end{sidewaystable}"
                % (tag, cap, size, longtable_to_tabular(pandoc(table_md))))
    lines = extract_longtable(pandoc(table_md))
    top = next(i for i, l in enumerate(lines) if "\\toprule" in l)
    end = next(i for i, l in enumerate(lines) if "\\endhead" in l)
    lines[top:top] = (["\\multicolumn{%d}{@{}p{\\linewidth}@{}}{\\normalsize "
                       "\\textbf{Table %s.} %s}\\\\[8pt]" % (pipes - 1, tag, cap)]
                      + lines[top:end] + ["\\endfirsthead"])
    if size:
        return "\\begingroup%s\n%s\n\\endgroup" % (size, "\n".join(lines))
    return "\n".join(lines)


def callouts(text: str, kind: str, supplementary: bool = False):
    """The floats of one kind that the text calls out, in order of first call.

    Only the singular form counts ('Table 2', 'Figure S1'). Plural sweeps
    such as 'Tables S4, S7 and S8' are lists, not callouts, and a caption's
    own leading label is not a callout either.
    """
    text = re.sub(r"(?m)^\*\*(?:Figure|Table) S?\d+\.", "", text)
    number = r"S\d+" if supplementary else r"\d+"
    return list(dict.fromkeys(re.findall(rf"\b{kind} ({number})(?!\d)", text)))


def check_floats(kind: str, called, captioned):
    """Every called float has a caption and every caption a callout."""
    called, captioned = set(called), set(captioned)
    if called - captioned:
        raise SystemExit(f"[make_submission] {kind}(s) called out in the "
                         f"text but not captioned: {sorted(called - captioned)}")
    if captioned - called:
        raise SystemExit(f"[make_submission] {kind}(s) captioned but never "
                         f"called out: {sorted(captioned - called)}")


def anchor_paragraph(paras, kind: str, number: int) -> int:
    """Index of the paragraph carrying the first '<Kind> N' callout.

    The search covers the whole body, so a float first called out in Methods
    is placed there. No digit may follow the number, so 'Table 1' does not
    match 'Table 10' while 'Figure 4a' does match Figure 4, and 'Table S1' never matches because of the S.
    """
    pat = re.compile(rf"\b{kind} {number}(?!\d)")
    for i, p in enumerate(paras):
        if pat.search(p):
            return i
    raise SystemExit(f"[make_submission] no callout found for {kind} {number}")


def continue_after_display(tex: str) -> str:
    """No paragraph indent where a sentence goes on after a formula."""
    return re.sub(r"(\\\]\n\n)(?=[a-z])", r"\1\\noindent ", tex)


def build_body(body_md: str, fig_blocks, tab_blocks) -> str:
    paras = body_md.split("\n\n")
    inserts = {}  # paragraph index -> [latex floats]
    for n in sorted(fig_blocks):
        idx = anchor_paragraph(paras, "Figure", n)
        inserts.setdefault(idx, []).append(figure_float(n, fig_blocks[n]))
    for n in sorted(tab_blocks):
        idx = anchor_paragraph(paras, "Table", n)
        inserts.setdefault(idx, []).append(table_float(n, tab_blocks[n]))
    out = []
    for i, p in enumerate(paras):
        if p.strip() == BOX_TABLE_TITLE:
            # raw LaTeX throughout: pandoc would leave the markdown bold as is
            p = "\\medskip\\noindent\\textbf{%s}" % p.strip().strip("*")
        if i and paras[i - 1].strip() == BOX_TABLE_TITLE:
            p = p.replace(BOX_TABLE_RULE, BOX_TABLE_RULE_SET, 1)
        out.append(p)
        out.extend(inserts.get(i, []))
    return continue_after_display(
        pandoc(strip_heading_numbers("\n\n".join(out))))


def supplement(si_md: str):
    """The supplement's markdown -> LaTeX, with its parts and float labels.

    Figure S-blocks become embedded floats with hand-set labels, never
    \\caption, which would number them "Figure 1". Each table is rendered on
    its own and keeps the caption paragraph above it.
    """
    si_parts = re.findall(r"(?m)^## ([A-Z])\. ", si_md)
    si_paras, si_tables, si_fig_tags, si_tab_tags = [], [], [], []
    for para in si_md.split("\n\n"):
        m = SI_FIGURE_CAPTION.match(para.strip())
        if m:
            tag, cap_title, cap_rest = m.groups()
            if tag not in SI_FIGURE_MAP:
                raise SystemExit(f"[make_submission] Figure {tag} has a "
                                 "caption in the draft but no SI_FIGURE_MAP "
                                 "entry")
            si_fig_tags.append(tag)
            cap = pandoc(f"**{cap_title.strip()}** {cap_rest.strip()}")
            si_paras.append(
                "\\begin{figure}[!htbp]\n\\centering\n"
                "\\includegraphics{figs/%s}\n"
                "\\par\\vspace{4pt}\n"
                "\\begin{minipage}{\\textwidth}\\small \\textbf{Figure %s.} %s"
                "\\end{minipage}\n\\end{figure}" % (SI_FIGURE_MAP[tag], tag, cap))
        elif para.lstrip().startswith("|"):
            # Tables are rendered one at a time so each can be sized on its
            # own. A plain alphanumeric token stands in for the table through
            # the prose pass and is swapped for the LaTeX afterwards. The
            # caption paragraph precedes its table in the draft and is set
            # inside the table, so the two never separate.
            prev = si_paras[-1] if si_paras else ""
            cm = SI_TABLE_CAPTION.match(prev.strip())
            if not cm:
                raise SystemExit("[make_submission] a supplementary table "
                                 "has no '**Table Sn. ...**' caption "
                                 "paragraph directly above it")
            tag = cm.group(1)
            si_tab_tags.append(tag)
            si_paras.pop()    # the table carries its own caption
            si_tables.append(si_table_latex(para, tag, prev))
            si_paras.append(f"SITABLEPLACEHOLDER{len(si_tables) - 1}END")
        else:
            si_paras.append(para)
    si_body_latex = continue_after_display(pandoc("\n\n".join(si_paras)))
    for i, tex in enumerate(si_tables):
        token = f"SITABLEPLACEHOLDER{i}END"
        if si_body_latex.count(token) != 1:
            raise SystemExit(f"[make_submission] SI table {i} placeholder "
                             "did not survive pandoc intact")
        si_body_latex = si_body_latex.replace(token, tex)
    if "LTcaptype" in si_body_latex:
        raise SystemExit("[make_submission] an SI longtable kept its "
                         "\\LTcaptype wrapper")
    return si_body_latex, si_parts, si_fig_tags, si_tab_tags


def front_matter(draft: str) -> dict:
    """Title, author lines, abstract (markdown) and keywords of the draft.

    Anchored on the title heading, never on offsets. The abstract is every
    paragraph between the two bold labels: four, each opening with its own
    bold run-in heading.
    """
    lines = draft.splitlines()
    t_at = next(i for i, l in enumerate(lines) if l.startswith("# "))
    m = re.search(r"\*\*Abstract\*\*\s*\n\n(.*?)\n\n\*\*Keywords\*\*\s*(.*?)\n",
                  draft, re.S)
    corr = re.search(r"\*\*Corresponding author:\*\*\s*(.*?),\s*(.*)$",
                     draft, re.M)
    if not m or not corr:
        raise SystemExit("could not locate the abstract, keywords or "
                         "corresponding-author line")
    front = dict(
        title=lines[t_at].lstrip("# ").strip(),
        author=lines[t_at + 2].split("$")[0].strip(),
        affiliation=re.sub(r"^\$\^\{1\}\$\s*", "", lines[t_at + 4]).strip(),
        corresponding=corr.group(1).strip(), email=corr.group(2).strip(),
        abstract=m.group(1),
        keywords="; ".join(k.strip() for k in m.group(2).split("\u00b7")))
    empty = [k for k, v in front.items() if not v]
    if empty:
        raise SystemExit(f"empty in draft.md: {empty}")
    return front


# Shared by the three documents. \newcounter{none} serves the wrapper pandoc
# puts round an uncaptioned longtable ({\def\LTcaptype{none} ...}).
PREAMBLE = r"""\usepackage[margin=1in]{geometry}
\usepackage{graphicx}
\usepackage{amsmath,amssymb,amsfonts}
\usepackage{booktabs}
\usepackage{longtable}
\usepackage{array}
\usepackage{calc}
\usepackage{textcomp}
\usepackage{rotating}
\usepackage{etoolbox}
\usepackage{listings}
\usepackage[numbers,sort&compress]{natbib}
\usepackage[hidelinks]{hyperref}
% url.sty sets < and > as angle brackets outside typewriter; a DOI needs the
% characters themselves
\newcommand{\doi}[1]{doi:~\begingroup\urlstyle{tt}\href{https://doi.org/\detokenize{#1}}{\nolinkurl{#1}}\endgroup}
\providecommand{\tightlist}{\setlength{\itemsep}{0pt}\setlength{\parskip}{0pt}}
\newcounter{none}
% a code block wraps at spaces instead of running off the page (fill() turns
% pandoc's verbatim into a listing, which can do that)
\lstset{basicstyle=\ttfamily\footnotesize,columns=fixed,basewidth=0.5em,
  keepspaces=true,breaklines=true,breakatwhitespace=true,breakindent=2em}
\raggedbottom"""

TITLE_BLOCK = r"""\hypersetup{pdftitle={<<TITLE>>},pdfauthor={<<AUTHOR>>}}
\author{<<AUTHOR>>\\[6pt]
  {\small <<AFFIL>>}\\[2pt]
  {\small Corresponding author: <<CORRESPONDING>>, \texttt{<<EMAIL>>}}}
\date{}
\maketitle"""

MAIN_TEMPLATE = r"""%% Generated by paper/make_submission.py -- DO NOT EDIT BY HAND.
%% Canonical source: paper/draft.md + paper/references.bib.
\documentclass[12pt]{article}
<<PREAMBLE>>
\usepackage{setspace}
\usepackage{lineno}
\doublespacing
% a table in running text (the Statement of Significance) is set single-spaced,
% as the floats already are
\AtBeginEnvironment{longtable}{\singlespacing\setlength{\extrarowheight}{4pt}}

\begin{document}
\linenumbers

\title{<<TITLE>>}
<<TITLE_BLOCK>>

\begin{abstract}
<<ABSTRACT>>

\medskip\noindent\textbf{Keywords:} <<KEYWORDS>>
\end{abstract}

<<BODY>>

<<DECLARATIONS>>

\bibliographystyle{unsrtnat}
\bibliography{references}

\end{document}
"""

SI_TEMPLATE = r"""%% Generated by paper/make_submission.py -- DO NOT EDIT BY HAND.
%% Canonical source: paper/draft.md (the Supplementary Information section).
\documentclass[11pt]{article}
<<PREAMBLE>>
\setcounter{secnumdepth}{0}% the parts keep their own letters

\begin{document}

\title{Supplementary Information for: <<TITLE>>}
<<TITLE_BLOCK>>

\noindent <<INVENTORY>>

<<SIBODY>>

\bibliographystyle{unsrtnat}
\bibliography{references}

\end{document}
"""

PREPRINT_TEMPLATE = r"""%% Generated by paper/make_submission.py -- DO NOT EDIT BY HAND.
%% The copy to send to people: single-spaced, the supplement after the references.
\documentclass[11pt]{article}
\usepackage[T1]{fontenc}
<<PREAMBLE>>
\usepackage{newtxtext,newtxmath}
\usepackage{microtype}
\usepackage{xcolor}
\usepackage{needspace}
\usepackage{fancyhdr}
\definecolor{link}{RGB}{0,64,122}
\hypersetup{colorlinks=true,allcolors=link}
\pagestyle{fancy}
\fancyhf{}
\fancyhead[L]{\small <<AUTHOR>>}
\fancyhead[R]{\small\itshape Hospital-level certification of answered-case error}
\fancyfoot[C]{\small\thepage}
\renewcommand{\headrulewidth}{0.3pt}
\setlength{\headheight}{14pt}
\fancypagestyle{plain}{\fancyhf{}\fancyfoot[C]{\small\thepage}\renewcommand{\headrulewidth}{0pt}}
\setlength{\textfloatsep}{14pt plus 2pt minus 2pt}
\setlength{\intextsep}{12pt plus 2pt minus 2pt}
\renewcommand{\topfraction}{0.9}
\renewcommand{\bottomfraction}{0.8}
\renewcommand{\textfraction}{0.08}
\renewcommand{\floatpagefraction}{0.75}
\widowpenalty=10000
\clubpenalty=10000
% a heading never sits alone at the foot of a page, even above a long table
\pretocmd{\section}{\needspace{12\baselineskip}}{}{}
\pretocmd{\subsection}{\needspace{7\baselineskip}}{}{}
\AtBeginEnvironment{longtable}{\small\setlength{\extrarowheight}{2pt}}
% keep the list of commands on one page
\lstset{basicstyle=\ttfamily\scriptsize}
\BeforeBeginEnvironment{lstlisting}{\needspace{18\baselineskip}}

\begin{document}

\title{\vspace{-2em}\bfseries\Large <<TITLE>>}
<<TITLE_BLOCK>>
\begin{center}\vspace{-1.5em}\small Preprint, <<DATE>>. Not peer reviewed.\end{center}

\begin{abstract}
<<ABSTRACT>>

\medskip\noindent\textbf{Keywords:} <<KEYWORDS>>
\end{abstract}

<<BODY>>

<<DECLARATIONS>>

\bibliographystyle{unsrtnat}
{\small\bibliography{references}}

\clearpage
\setcounter{secnumdepth}{0}
\section{Supplementary Information}
<<SIBODY>>

\end{document}
"""


def draw_figures(into: Path, font: str | None = None):
    """Figures 2 on and the supplementary ones from the released data, and
    Figure 1 from pipeline.tex. `font` names another lettering for all."""
    subprocess.run([sys.executable, "-B",
                    str(PAPER / "figures-src" / "render_figures.py"),
                    "--out", str(into)] + (["--font", font] if font else []),
                   cwd=ROOT, check=True)
    source = "pipeline.tex" if not font else (
        "\\def\\pipelinefont{\\usepackage{mathptmx}\\usepackage{helvet}}"
        "\\input{pipeline.tex}")
    r = subprocess.run(
        ["pdflatex", "-interaction=nonstopmode", "-jobname=pipeline",
         f"-output-directory={into}", source],
        cwd=PAPER / "figures-src", capture_output=True)
    if r.returncode or not (into / "pipeline.pdf").exists():
        raise SystemExit("pipeline.tex failed to compile:\n"
                         + r.stdout.decode("utf-8", "replace")[-2000:])


def compile_tex(folder: Path, base: str):
    """pdflatex, bibtex, pdflatex twice. Returns (unresolved, overfull)."""
    tex = ["pdflatex", "-interaction=nonstopmode", f"{base}.tex"]
    for cmd in (tex, ["bibtex", base], tex, tex):
        r = subprocess.run(cmd, cwd=folder, capture_output=True)
        if r.returncode and cmd is tex:
            out = r.stdout.decode("utf-8", "replace")
            errs = [l for l in out.splitlines() if l.startswith("!")]
            raise SystemExit(f"pdflatex ({base}) failed:\n"
                             + "\n".join(errs[:20]))
    log = (folder / f"{base}.log").read_text(encoding="utf-8",
                                             errors="replace").splitlines()
    unresolved = [l for l in log
                  if "undefined" in l.lower() and "warning" in l.lower()]
    for l in unresolved[:20]:
        print(f"[{base}] unresolved: {l}")
    overfull = sum(1 for l in log if l.startswith("Overfull"))
    print(f"[make_submission] {base}.log: Overfull boxes = {overfull}")
    return len(unresolved), overfull


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--no-compile", action="store_true",
                    help="emit the LaTeX project without running pdflatex")
    ap.add_argument("--strict", action="store_true",
                    help="release gate: author blanks, missing declarations, "
                         "unresolved citations and "
                         "Overfull budgets fail the build instead of warning")
    ap.add_argument("--max-overfull-main", type=int, default=None,
                    help="fail when main.log has more Overfull boxes than this")
    ap.add_argument("--max-overfull-si", type=int, default=None,
                    help="fail when si.log has more Overfull boxes than this")
    args = ap.parse_args()

    failures = []

    def lapse(msg: str):
        """A defect the draft can still carry while it is being revised.

        Printed loudly and tolerated by default, so the build keeps working
        between editing sessions. Under --strict it is recorded as a failure:
        the build runs on, lists every failure at the end and exits non-zero.
        """
        if args.strict:
            failures.append(msg)
            print(f"[make_submission] --strict FAILURE: {msg}")
        else:
            print(f"[make_submission] WARNING: {msg}")

    raw = (PAPER / "draft.md").read_text(encoding="utf-8")
    notes = re.findall(r"<!--\s*AUTHOR:\s*(.*?)-->", raw, re.S)
    draft = strip_comments(raw)
    if "<!--" in draft or "-->" in draft:
        raise SystemExit("[make_submission] an HTML comment in draft.md is "
                         "not closed")
    if notes:
        print(f"[make_submission] {len(notes)} note(s) to the author "
              "(<!--AUTHOR: ...-->) remain in draft.md; they are not printed")
        if args.strict:
            lapse(f"{len(notes)} note(s) to the author remain:\n    "
                  + "\n    ".join(n.strip()[:100] for n in notes))

    tbc = sorted(set(re.findall(r"\[\[TBC:[^\]]*\]\]", draft)))
    if tbc:
        print("=" * 72)
        print("WARNING: author-supplied blanks remain (the PDF will show "
              "them verbatim):")
        for t in tbc:
            print(f"  {t}")
        print("=" * 72)
        if args.strict:
            lapse(f"{len(tbc)} [[TBC:...]] blank(s) remain: {', '.join(tbc)}")

    front_md = front_matter(draft)
    title, author_names = front_md["title"], front_md["author"]
    affil, email = front_md["affiliation"], front_md["email"]
    corresponding = front_md["corresponding"]
    keywords = front_md["keywords"]
    abstract_latex = pandoc(front_md["abstract"])

    # ---- sections ---------------------------------------------------------
    sections = dict(split_sections(draft))
    order = [name for name, _ in split_sections(draft)]
    body_names = [n for n in order
                  if re.match(r"^\d+\s", n)]           # '1 Introduction' ...
    si_name = "Supplementary Information"
    if si_name not in sections:
        raise SystemExit(f"[make_submission] no '# {si_name}' heading")

    # Every heading after the SI is back matter, and back matter is emitted
    # only through DECLARATIONS. A heading that is not listed would silently
    # fall out of the PDF -- '# References' does that by design; a
    # declaration must not.
    back = [n for n in order[order.index(si_name) + 1:]
            if n not in BACK_MATTER_OTHER]
    stray = [n for n in back if n not in DECLARATIONS]
    if stray:
        raise SystemExit(
            "[make_submission] back-matter heading(s) not in DECLARATIONS "
            f"(add them there or they will not be emitted): {stray}")
    if back != [n for n in DECLARATIONS if n in back]:
        lapse("the back-matter headings of draft.md are not in the order of "
              "DECLARATIONS; the PDF follows DECLARATIONS")

    body_md = "\n\n".join(f"# {n}\n\n{sections[n]}" for n in body_names)
    fig_blocks = parse_float_blocks(sections["Figures"], "Figure")
    tab_blocks = parse_float_blocks(sections["Tables"], "Table")
    if set(fig_blocks) != set(FIGURE_MAP):
        raise SystemExit(f"figure blocks {sorted(fig_blocks)} != map "
                         f"{sorted(FIGURE_MAP)}")
    check_floats("Figure", map(int, callouts(body_md, "Figure")), fig_blocks)
    check_floats("Table", map(int, callouts(body_md, "Table")), tab_blocks)

    body_latex = build_body(body_md, fig_blocks, tab_blocks)

    # ---- Supplementary Information document --------------------------------
    # Its parts keep their own letters ('## A. ...'), so heading labels are
    # not stripped here. A float stays where the supplement has it. Figure
    # S-blocks become embedded floats with hand-set labels, never \caption --
    # that would number them "Figure 1".
    si_md = sections[si_name]
    si_body_latex, si_parts, si_fig_tags, si_tab_tags = supplement(si_md)
    missing_si = [t for t in SI_FIGURE_MAP if t not in si_fig_tags]
    if missing_si:
        lapse(f"SI figure(s) mapped but not captioned in the draft: "
              f"{missing_si}")
    # a supplementary float may be called out from the main text or from the
    # supplement itself
    both = body_md + "\n\n" + si_md
    check_floats("Supplementary figure", callouts(both, "Figure", True),
                 si_fig_tags)
    check_floats("Supplementary table", callouts(both, "Table", True),
                 si_tab_tags)

    def by_number(tags):
        return sorted(tags, key=lambda t: int(t[1:]))

    def span(kind, tags):
        tags = by_number(tags)
        return (f"{kind}s {tags[0]} to {tags[-1]}" if len(tags) > 1
                else f"{kind} {tags[0]}")

    # The supplement's opening line is generated from what was parsed, so it
    # cannot drift from the draft.
    inventory = (f"This file holds parts {si_parts[0]} to {si_parts[-1]}, "
                 f"{span('Table', si_tab_tags)} and "
                 f"{span('Figure', si_fig_tags)}.")
    in_main = (callouts(body_md, "Table", True)
               + callouts(body_md, "Figure", True))
    by_mention = all(
        tags == by_number(tags)
        for tags in (callouts(body_md, "Table", True),
                     callouts(body_md, "Figure", True)))
    in_order = (si_tab_tags == by_number(si_tab_tags)
                and si_fig_tags == by_number(si_fig_tags))
    if (by_mention and not in_order
            and set(in_main) == set(si_tab_tags + si_fig_tags)):
        inventory += (" Tables and figures are numbered in order of first "
                      "mention in the main article, not in the order in "
                      "which they appear here.")
    print(f"[make_submission] SI: parts {si_parts[0]}-{si_parts[-1]}, "
          f"{len(si_fig_tags)} figures ({', '.join(si_fig_tags)}), "
          f"{len(si_tab_tags)} tables ({', '.join(si_tab_tags)})")

    decl_parts = []
    for name in DECLARATIONS:
        if name not in sections:
            lapse(f"missing back-matter section: '{name}' (the PDF will "
                  "omit it)")
            continue
        decl_parts.append(f"\\section*{{{pandoc(name)}}}\n\n"
                          f"{pandoc(sections[name])}")
    decl_latex = "\n\n".join(decl_parts)

    # ---- assemble ---------------------------------------------------------
    def fill(template, **slots):
        template = (template.replace("<<PREAMBLE>>", PREAMBLE)
                    .replace("<<TITLE_BLOCK>>", TITLE_BLOCK))
        for key, value in slots.items():
            template = template.replace(f"<<{key}>>", value)
        left = re.findall(r"<<[A-Z_]+>>", template)
        if left:
            raise SystemExit(f"[make_submission] unfilled template slots: "
                             f"{sorted(set(left))}")
        return breakable_paths(template).replace("{verbatim}", "{lstlisting}")

    front = dict(TITLE=pandoc(title), AUTHOR=author_names,
                 AFFIL=pandoc(affil), CORRESPONDING=corresponding,
                 EMAIL=email)
    main_tex = fill(MAIN_TEMPLATE, ABSTRACT=abstract_latex,
                    KEYWORDS=keywords, BODY=body_latex,
                    DECLARATIONS=decl_latex, **front)
    # in its own file the supplement's parts are sections, not subsections
    si_tex = fill(SI_TEMPLATE, INVENTORY=inventory,
                  SIBODY=si_body_latex.replace("\\subsection{", "\\section{"),
                  **front)
    today = datetime.date.today()

    def linked(tex):
        """Make the bare addresses and DOIs of the back matter clickable."""
        tex = re.sub(r"(?<![{/])(https://[^\s,;)]+[^\s,;).])",
                     r"\\href{\1}{\1}", tex)
        return re.sub(r"DOI: (10\.\d+/[\w.]+\w)",
                      r"DOI: \\href{https://doi.org/\1}{\1}", tex)

    preprint_tex = fill(PREPRINT_TEMPLATE, ABSTRACT=abstract_latex,
                        KEYWORDS=keywords, BODY=body_latex,
                        DECLARATIONS=linked(decl_latex), SIBODY=si_body_latex,
                        DATE=f"{today.day} {today:%B %Y}", **front)
    for name, tex in (("main", main_tex), ("si", si_tex),
                      ("preprint", preprint_tex)):
        if "<!--" in tex:
            raise SystemExit(f"[make_submission] an HTML comment reached "
                             f"{name}.tex")

    if BUILD.exists():
        # ignore_errors: a shell sitting in the build dir must not kill the
        # build. Contents are cleared and the locked root survives.
        shutil.rmtree(BUILD, ignore_errors=True)
    (BUILD / "figs").mkdir(parents=True, exist_ok=True)
    (BUILD / "main.tex").write_text(main_tex, encoding="utf-8", newline="\n")
    (BUILD / "si.tex").write_text(si_tex, encoding="utf-8", newline="\n")
    (BUILD / "preprint.tex").write_text(preprint_tex, encoding="utf-8",
                                        newline="\n")
    shutil.copy(PAPER / "references.bib", BUILD / "references.bib")
    draw_figures(BUILD / "figs")

    # every figure as a separate file: Fig1.pdf, Fig2.pdf, ..., FigS5.pdf
    with zipfile.ZipFile(OUT / "CertGate_figures.zip", "w") as z:
        z.write(BUILD / "figs" / "pipeline.pdf", "Fig1.pdf")
        for f in list(FIGURE_MAP.values())[1:] + list(SI_FIGURE_MAP.values()):
            z.write(BUILD / "figs" / f, f)
    print(f"[make_submission] wrote {BUILD / 'main.tex'}, "
          f"{BUILD / 'si.tex'} and {OUT / 'CertGate_figures.zip'}")

    def finish():
        if failures:
            raise SystemExit(f"[make_submission] {len(failures)} failure(s):\n  "
                             + "\n  ".join(failures))

    if args.no_compile:
        return finish()

    # ---- compile ----------------------------------------------------------
    budgets = {"main": args.max_overfull_main, "si": args.max_overfull_si}
    for base in ("main", "si", "preprint"):
        unresolved, n_over = compile_tex(BUILD, base)
        if unresolved:
            lapse(f"{base} has {unresolved} unresolved reference(s)")
        cap = budgets.get(base)
        if cap is not None and n_over > cap:
            failures.append(f"{base}.log has {n_over} Overfull boxes, over "
                            f"the budget of {cap}")
    shutil.copy(BUILD / "main.pdf", OUT / PDF_NAME)
    shutil.copy(BUILD / "si.pdf", OUT / SI_PDF_NAME)
    shutil.copy(BUILD / "preprint.pdf", OUT / PREPRINT_PDF_NAME)
    print(f"[make_submission] wrote {OUT / PDF_NAME}, "
          f"{OUT / SI_PDF_NAME} and {OUT / PREPRINT_PDF_NAME}")
    finish()


if __name__ == "__main__":
    main()
