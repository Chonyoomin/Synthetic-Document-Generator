from synthdoc.html_evaluation import CRITERIA


def evaluation(passed=True):
    return dict(passed=passed,assessments=[dict(criterion=key,evidence='The saved rendered page provides readable and coherent '+key) for key in CRITERIA],
        findings=[] if passed else [dict(criterion='request_compliance',view='requested',target='body',evidence='The opening text omits the requested evening timetable.',fix='Explain the evening timetable in the opening paragraph.')])
