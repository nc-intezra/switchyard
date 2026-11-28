# Switchyard guides

| Guide | For | Source |
| --- | --- | --- |
| Administrator Guide | People who install and run Switchyard, and the `admin` role | [admin/guide.md](admin/guide.md) |
| Operator Guide | Network engineers who make changes (`operator` role) | [operator/guide.md](operator/guide.md) |
| User Guide | Everyone who looks things up (`viewer` role) | [user/guide.md](user/guide.md) |

Each guide is one Markdown file, readable here on GitHub. The build turns each
into a PDF with a cover page, a numbered table of contents, page references and
an index. Every release has the PDFs attached, and the **Guides** workflow
builds them for any pull request that touches this folder.

## Building the PDFs

You need Python 3.10+ and Pango (`libpango-1.0-0` on Debian/Ubuntu, `pango` on
RHEL/Fedora/macOS).

```sh
python -m venv .venv && . .venv/bin/activate
pip install -r docs/guides/requirements.txt
python docs/guides/build.py            # all three, into dist/guides/
python docs/guides/build.py user --html  # one guide, and keep the HTML
```

## Writing

- Don't number headings; the build does it. `#` is a chapter, `##` a section,
  `###` a subsection. A chapter titled `Appendix A: …` is lettered.
- Link within a guide with the heading's GitHub anchor, such as
  `[Rack positions](#rack-positions)`. In the PDF the link shows its page.
- Add index entries as a comment under the heading they belong to. `;`
  separates entries and `!` makes a sub-entry:

  ```markdown
  ## acme mode
  <!-- index: TLS!ACME mode; Let's Encrypt -->
  ```

- Put screenshots in `docs/screenshots/` and link them relatively.
- Describe what the released code does. When a feature changes, update the
  guides in the same pull request.
