from pathlib import Path

from helpers import FakeBackend
from synthdoc.config import Settings
from synthdoc.contracts import Content,Request
from synthdoc.data_visuals import content_words
from synthdoc.engine import Engine
from test_contracts import settings_data
from test_research_paper import manuscript


def extended_manuscript():
    value=manuscript()
    value['title']='Topic grouping and retrieval effort in a small card archive'
    paper=value['manuscript']
    paper['abstract']='We examined how topic grouping changed retrieval effort in a bounded card archive. Three operators completed the same ordered queries under two shelf arrangements. We recorded inspected positions rather than elapsed time, allowing the comparison to focus on the route through the collection. Grouping reduced search effort for repeated topics but offered little advantage for isolated queries. The findings describe this collection and procedure only. They motivate a more varied study of query order, collection size and familiarity before any general recommendation is made.'
    paper['keywords']=['information retrieval','small collections','query order']
    sections=[
        ('Introduction',[
            'Small reading rooms often organize loose cards around the topics used by their regular visitors. Such arrangements can be convenient when several requests concern the same subject, yet the apparent benefit may depend on familiarity with the collection. We examine this distinction through a controlled comparison of two shelf arrangements in the Cedar reading room.',
            'Our aim is to describe the search path rather than to estimate a universal performance gain. The collection contains eighteen coded cards distributed across six topics. The topic labels are meaningful within the study but do not correspond to a public classification scheme. Each card is represented by one physical position, so an inspected position has an unambiguous interpretation.',
            'The comparison asks whether grouping changes the effort needed to retrieve a card when the query sequence is held constant. We also ask whether any change is concentrated in repeated topics. These questions separate the arrangement of material from the composition of the requests, which could otherwise be mistaken for an effect of the shelving rule.']),
        ('Methods',[
            'Luma Vey prepared two arrangements from the same card set. In the first, cards followed their accession order. In the second, cards sharing a topic were placed together while their accession order within each group was retained. Eren Solm checked both arrangements against a sealed directory before the retrieval sessions began.',
            'Three operators each completed eighteen queries in both arrangements. The queries named a card through its topic and a short descriptor. Operators recorded every position inspected, including the final matching position. They returned to the entrance marker before each query. The directory was unavailable during retrieval, and no card was moved during a session.',
            'The arrangement order alternated across operators to reduce a simple practice explanation. The same query sequence was used in both conditions, however, so the procedure did not eliminate every form of learning. We retained the full position sequence in the study record and summarized effort separately for repeated and isolated topic requests.']),
        ('Results',[
            'The grouped arrangement required fewer inspected positions for repeated topic requests. Operators often returned directly to a previously visited group and then checked adjacent cards. In the accession arrangement, the same topic could occupy separated positions, so returning to one familiar card did not reliably identify the location of the next requested card.',
            'Isolated topic requests showed a smaller and less consistent difference. Some began near the relevant group by chance, while others required several groups to be inspected. This pattern suggests that the query sequence contributed to the observed benefit. The grouped arrangement was not uniformly easier for every request in the recorded sequence.',
            'Operator notes also described a distinction between finding a group and finding a card within it. Group recognition sometimes shortened the first part of the search, but similar descriptors still required careful comparison. No incorrect final retrieval was retained in the summary; an operator who initially chose the wrong card continued searching until the named card was located.']),
        ('Discussion',[
            'These observations support a limited account of grouping as a way to reuse location knowledge across related requests. They do not establish that topic grouping is preferable for every collection. When topics are rarely repeated, the cost of identifying the correct group may offset the benefit of keeping related cards together.',
            'The distinction matters for interpreting apparently simple retrieval measures. A shorter path can reflect a better arrangement, a more favorable query order, or greater familiarity with the material. Holding the card set constant removes one source of variation but does not make these explanations equivalent. Our procedure exposes the query sequence so that later comparisons can vary it deliberately.',
            'The operator notes suggest a further question about label design. If two topic names are easily confused, a grouped arrangement may encourage an early but incorrect choice. Clear labels could reduce this uncertainty without changing the position of any card. A later study should examine label clarity separately from physical grouping rather than combining both changes in one condition.']),
        ('Limitations',[
            'The archive was small, and the operators encountered every card more than once. The measured search paths therefore describe a setting in which familiarity can accumulate quickly. A larger collection may impose different demands on memory and navigation. The present observations cannot establish how retrieval effort scales with collection size.',
            'Inspected positions are also an incomplete measure of effort. Two inspections may require different amounts of reading, and a short physical path can still involve a difficult decision. We did not record elapsed time or confidence. These omissions make the comparison easier to audit but limit the kinds of conclusions that can be drawn from it.',
            'Finally, the query order was fixed rather than sampled from regular visitors. Repeated topics were intentionally present so that reuse of location knowledge could be observed. A collection serving a different mix of requests might produce a different pattern. The study should therefore be read as a bounded analysis of one procedure, not as a recommendation for all reading rooms.']),
        ('Conclusion',[
            'Topic grouping reduced inspected positions mainly when requests revisited familiar topics in this small archive. The result is consistent with reuse of location knowledge, while the isolated queries show that the advantage was conditional. A subsequent comparison should vary query order, topic labels and collection size independently, preserving the complete search records needed to distinguish those effects.'
        ])]
    paper['sections']=[dict(heading=heading,paragraphs=paragraphs) for heading,paragraphs in sections]
    paper['references']=[
        'Navi Orrel. Ordered card collections and local search paths. Cedar Methods Notes, volume 4, pages 11-27, 2024.',
        'Luma Vey and Eren Solm. Topic labels in small reading rooms. Atrium Working Papers, volume 2, pages 5-19, 2025.',
        'Mira Talen. Query order and the reuse of location knowledge. Fenwick Collection Studies, volume 7, pages 32-48, 2023.',
        'Oren Selvi. Recording retrieval paths without time measurements. North Alcove Review, volume 3, pages 16-29, 2025.'
    ]
    return value


def build_paper(root,content=None):
    content=content or manuscript()
    settings=Settings.model_validate(dict(settings_data(root),native_library_dir=str(Path('.runtime/pdf/lib').resolve())))
    settings.models['large'].output_tokens=16000
    backend=FakeBackend();backend.responses['Content'].append(content)
    engine=Engine(settings,backend)
    request=Request(topic='Topic grouping in a small card archive',layout='research_paper',target_words=content_words(Content.model_validate(content),'research_paper'))
    result=engine.execute(engine.submit(request))
    return engine,result['documents'][0]
