import re


def connected_output_instruction(prompt):
    text=re.sub(r'```[\s\S]*?```|`[^`\n]*`|"[^"\n]*"|“[^”\n]*”|(?<!\w)\'[^\'\n]*\'(?!\w)|‘[^’\n]*’', ' QUOTED_CONTENT ', prompt)
    outputs=r'(?:PDFs?|documents?|records?|outputs?|artifacts?|captures?|screenshots?|pages?|reports?|letters?|conversations?)'
    relation=r'(?:connected|related|continuing|correlated|shared[- ]scenario)'
    modifier=r'(?!(?:about|with|without|containing|including|in|on|for|from|of|and|but|not|QUOTED_CONTENT)\b)[A-Za-z][A-Za-z0-9_-]{0,39}'
    commands=r'(?:please\s+)?(?:(?:do\s+not|don\x27t|never)\s+)?(?:keep|make|connect|relate|create|generate|produce|write|render|share)\b'
    clauses=re.split(r'[.!?;\n]|,\s*(?:(?:and|but|then)\s+)?(?='+commands+r')|\s+(?:and|but|then)\s+(?='+commands+r')',text,flags=re.I)
    selected=False
    for clause in clauses:
        clause=re.split(r'\b(?:about|discuss(?:ing)?|explain(?:ing)?|describ(?:e|ing))\b|\b(?:body|topic|title|quote|caption)\s*:',clause,flags=re.I)[0]
        negative=re.search(r'\b(?:do not|don\x27t|never|must not|should not)\s+(?:keep|make|create|generate|produce|write|render|connect|relate|share)\b',clause,re.I)
        if negative or re.search(r'\b(?:unrelated|independent|not connected|without (?:a )?(?:shared|connected))\b',clause,re.I):
            if re.search(relation+r'|\b(?:unrelated|independent|connect|relate)\b',clause,re.I):
                selected=False
            continue
        if re.search(r'\b(?:create|generate|make|produce|write|render|give me)\b[^.!?;]{0,100}\b'+relation+r'\s+(?:'+modifier+r'\s+){0,6}'+outputs+r'\b',clause,re.I):
            selected=True
        if re.search(r'\b(?:create|generate|make|produce|write|render)\b[^.!?;]{0,80}\b'+outputs+r'\s+(?:(?:that|which)\s+are|to be|as)\s+'+relation+r'\b',clause,re.I):
            selected=True
        if re.search(r'\b(?:these|they|the outputs|the documents)\s+(?:must |should )?share\s+(?:one|the same)\s+(?:case|scenario|story)\b',clause,re.I):
            selected=True
        if re.search(r'\b(?:keep|make)\s+(?:them|these|the\s+'+outputs+r')\s+(?:closely\s+)?'+relation+r'\b',clause,re.I):
            selected=True
        if re.search(r'\b(?:create|generate|make|produce|write|render)\b[^.!?;]{0,100}\b'+outputs+r'\b[^.!?;]{0,70}\b(?:from|in|for|sharing|with)\s+(?:one|a shared|the same)\s+(?:invented\s+)?(?:case|scenario|story)\b',clause,re.I):
            selected=True
    return selected
