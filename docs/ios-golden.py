"""iOS Swift testleri için altın vektörü yeniden üretir:  python3 docs/ios-golden.py  (depo kökünden)."""
import os, sys
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import bypass
hello = bypass.make_client_hello("discord.com")
s = bypass.find_sni(hello)
out = ["// Otomatik üretildi (docs/ios-golden.py).", "import Foundation", "", "enum Golden {",
       f'    static let helloHex = "{hello.hex()}"',
       f"    static let sni: (start: Int, length: Int) = ({s[0]}, {s[1]})",
       "    static let segmentLengths: [String: [Int]] = ["]
for st in bypass.STRATS:
    out.append(f'        "{st["name"]}": {[len(x) for x in bypass.plan_segments(hello, st)]},')
out += ["    ]", "}", ""]
open("ios/BypassCore/Tests/BypassCoreTests/Golden.swift", "w").write("\n".join(out))
