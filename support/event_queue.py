import queue




subscribers = {}  #every conversation is queue1,2,3....



def subscribe(conversation_id): #staff wants to see the events that is for subscribers
    q = queue.Queue() #create empty queue for this browser tab

    if conversation_id not in subscribers:
        subscribers[conversation_id] = []
    
    subscribers[conversation_id].append(q)
    return q


def unsubscribe(conversation_id, q):
    if conversation_id in subscribers:
        subscribers[conversation_id].remove(q)
        if not subscribers[conversation_id]:
             del subscribers[conversation_id]

def publish(conversation_id, event):
    if conversation_id in subscribers:
        for q in subscribers[conversation_id]:
            q.put(event)

#sentinal value - tells stream to stop
DONE = {"type": "done"}