import sys

sys.path.insert(0, ".")

from service import agent_graph, tags


if __name__ =="__main__":
    print(tags.get_write_count())
    r1=agent_graph.start("给第7块打标签 config",{"dept": "tech"},"c1","k1")
    print("场景1 start:", r1)
    print("场景1 resume:", agent_graph.resume("c1", True))
    print("场景1 计数:", tags.get_write_count())
    

    
    r2=agent_graph.start("给第8块打标签 deploy",{"dept": "tech"},"c2","k1")
    print("场景2 start:", r2)
    print("场景2 resume:", agent_graph.resume("c2", True))
    print("场景2 计数:", tags.get_write_count())

    print("场景3 开头计数:",tags.get_write_count())
    r3=agent_graph.start("给第9块打标签 text",{"dept": "tech"},"c3","k2")
    print("场景3 start:", r3)
    print("场景3 resume:", agent_graph.resume("c3", True))
    print("场景3 计数:", tags.get_write_count())

    print(tags.get(7),tags.get(8),tags.get(9))
