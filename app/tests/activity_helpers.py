import copy
from datetime import datetime,timedelta


TOPICS=['Archive shelves','Reading garden','Map cabinet','West doorway','Lantern repair','Winter notice','Index cards','Garden path','Quiet alcove','North stairs','Visitor desk','Book labels','Oak table','Window latch','Paper storage','Blue cupboard','Stone bench','Notice board','Floor plans','Library keys','Evening rota','Wall display','Tool basket','Room booking','Cedar drawers','Hall curtains','Guest register','Shelf brackets','Book trolley','Desk lamp']
PREVIEWS=['The shelves are ready for the revised catalog.','Please check the garden entrance after lunch.','A fresh map will help visitors find the cabinet.','We can leave the west doorway clear today.','The lantern glass arrived in good condition.','I have drafted a shorter notice for winter hours.','Several index cards need their headings checked.','The path can stay open during the morning visit.','Could we move the cushions into the alcove?','The north stairs will be cleaned before opening.','A volunteer can help at the visitor desk.','I sorted the labels into their subject groups.','The oak table fits beside the reading chair.','The latch needs a careful check before closing.','We found a dry corner for spare paper.','The cupboard has space for the remaining folders.','A shaded bench would suit that part of the garden.','The board is ready for the updated schedule.','I marked the accessible route on the floor plan.','Please leave the library keys with the evening host.','The revised rota leaves enough time for breaks.','Visitors asked for larger lettering on the display.','The tools are back in their usual basket.','We can reserve the room for the afternoon session.','The cedar drawers now close without catching.','We should wash the curtains before hanging them.','The register is beside the entrance for new guests.','I checked the brackets beneath the highest shelf.','The trolley wheels turn smoothly after cleaning.','The lamp provides enough light for close reading.']


def fill_activity(content,payload):
    result=copy.deepcopy(content)
    targets=payload.get('activity_plan',{}).get('targets',{})
    count=targets.get('adjacent_conversations',0)
    base=datetime.fromisoformat(result.get('messages',[{'timestamp':'2026-11-25T18:00:00'}])[-1]['timestamp'])
    if 'adjacent_conversations' in targets:
        result['conversations']=[dict(conversation_id='row_'+chr(97+i),name=TOPICS[i],preview=PREVIEWS[i],timestamp=(base-timedelta(minutes=i+1)).isoformat(),unread=i%3) for i in range(count)]
    return result
