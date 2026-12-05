import sys

from service import agent_graph, tags



if len(sys.argv) !=0:
    if "start"  in sys.argv[1]:
        retmessage=agent_graph.start("给第 7 块打个 config 标签", {"dept": "tech"}, "c1","c2")
        print(retmessage)
    if "confirm" in sys.argv[1]:
        retmessage=agent_graph.resume("c1", True)
        print(retmessage)
        print( tags.get(7))