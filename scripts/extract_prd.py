from pathlib import Path

from pypdf import PdfReader


def main():
    source = Path('output/pdf/synthetic_document_system_prd.pdf')
    pdf = PdfReader(source)
    register = pdf.pages[9].extract_text().split('Acceptance evidence describes')[0]
    import re

    matches = list(re.finditer(r'(?m)^FR-\d{2}\s*$', register))
    if len(matches) != 14:
        raise ValueError('Expected all 14 requirements in the PDF register')
    parts = ['# Synthetic Document Creation System PRD v1.1', f'Source: {source}. The PDF is authoritative.']
    for i, page in enumerate(pdf.pages, 1):
        if i == 10:
            continue
        text = page.extract_text().split('SYNTHETIC DOCUMENT SYSTEM  |')[0]
        parts.append(f'## Source page {i}\n' + '\n'.join('> ' + line for line in text.splitlines()))
    parts.append('## Requirement register')
    for i, match in enumerate(matches):
        end = matches[i + 1].start() if i + 1 < len(matches) else len(register)
        body = ' '.join(register[match.end():end].split())
        parts.append(f'## {match.group().strip()}\n{body}')
    Path('docs/PRD.md').write_text('\n\n'.join(parts) + '\n')


if __name__ == '__main__':
    main()
