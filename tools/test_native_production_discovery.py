import unittest
from native_production_discovery import NativeProductionDiscovery, OPERATION

class Game:
    def __init__(self): self.calls=[]
    def call(self,*args,**kw): self.calls.append((args,kw));return {}

class DiscoveryTest(unittest.TestCase):
    def test_read_payloads(self):
        g=Game();api=NativeProductionDiscovery(g)
        api.models('ENG',request_id='models');api.mios('ENG','0x300000046',request_id='mios')
        self.assertEqual(g.calls[0][0],(OPERATION,'models ENG'))
        self.assertEqual(g.calls[1][0],(OPERATION,'mios ENG 0x300000046'))
    def test_invalid_typed_handle_sends_nothing(self):
        g=Game();api=NativeProductionDiscovery(g)
        for bad in ['0x46','0x30000004f',70]:
            with self.assertRaises(ValueError):api.mios('ENG',bad,request_id='bad')
        self.assertEqual(g.calls,[])

if __name__=='__main__':unittest.main()
