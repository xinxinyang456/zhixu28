"""No model provider or account access in the local rule processor.
The existing Live path owns any explicitly enabled model requests.
"""
class AI:
    def __init__(self,db,path,group):
        db.execute("""CREATE TABLE IF NOT EXISTS ai_usage(
            id INTEGER PRIMARY KEY, at TEXT DEFAULT CURRENT_TIMESTAMP, kind TEXT, model TEXT, outcome TEXT, tokens INTEGER)""")
    def analyze(self,*args,**kwargs):
        return None
