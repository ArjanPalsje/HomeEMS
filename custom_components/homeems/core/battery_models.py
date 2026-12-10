"""Published round trips of home batteries: datasheets, independent tests and measurements shared on forums.

Used when the battery was not tested yet, or when the user chooses these values
over what HomeEMS measured. Each entry gives the round trip from socket to socket
(energy out against energy in) at one or more powers; HomeEMS recognises the
battery by the manufacturer and model of its device in Home Assistant.
"""

from __future__ import annotations

import re

# ha_match: lowercase pieces of which one must occur in "manufacturer model" of the battery's device
# points: [[W, round trip], ...] measured socket to socket; W 0: the power was not given (the same at every power)
MODELS: list[dict] = [{'manufacturer': 'Zendure',
  'model': 'SolarFlow 2400 AC / AC+',
  'ha_match': ['zendure solarflow 2400 ac', 'solarflow 2400 ac', 'solarflow2400ac', 'sf2400ac', 'sf 2400 ac'],
  'points': [[300.0, 0.822], [800.0, 0.845], [1200.0, 0.875], [2400.0, 0.878]],
  'basis': 'ac-ac',
  'confidence': 'medium',
  'sources': ['https://flarum-eu.zendure.tech/d/24709',
              'https://techtest.org/ac-batteriespeicher-effizienz-8-modelle-im-round-trip-test/',
              'https://www.zendure.com/products/zendure-solarflow-2400-ac'],
  'note': 'Best power-dependent data found. 300/1200/2400 W from one forum user (AC+ variant), 800 W from techtest; '
          'base 2400 AC assumed same power stage. Clear drop at low power (82% at 300 W).'},
 {'manufacturer': 'Zendure',
  'model': 'SolarFlow 1600 AC+',
  'ha_match': ['solarflow 1600 ac', 'solarflow1600ac', 'sf1600ac'],
  'points': [[800.0, 0.855]],
  'basis': 'ac-ac',
  'confidence': 'medium',
  'sources': ['https://techtest.org/ac-batteriespeicher-effizienz-8-modelle-im-round-trip-test/'],
  'note': 'Single AC round-trip value measured at 800 W output (best of the 8 units tested by techtest, Nov 2026).'},
 {'manufacturer': 'Marstek',
  'model': 'Venus E 3.0 (gen 3)',
  'ha_match': ['venus e 3', 'venuse 3', 'venus e gen 3', 'venus e v3', 'venuse v3', 'venuse3'],
  'points': [[800.0, 0.848]],
  'basis': 'ac-ac',
  'confidence': 'medium',
  'sources': ['https://techtest.org/ac-batteriespeicher-effizienz-8-modelle-im-round-trip-test/',
              'https://techtest.org/marstek-venus-e-gen-3-0-test-ac-batteriespeicher-mit-512-kwh-im-test-1000e-fuer-512-kwh/',
              'https://www.photovoltaikforum.com/thread/258512-marstek-venus-e-3-0-roundtrip-effizienz-gemessen/',
              'https://community.home-assistant.io/t/marstek-venus-e-3-0-efficiency-measurements-standby-losses-and-battery-friendly-control/1036131'],
  'note': 'Conversion RTE ~84-85% at moderate power; real-world incl. ~5-8 W standby and low-power zero-export '
          'operation lands ~78-80%. Datasheet >93.5% is one-way battery->AC max only.'},
 {'manufacturer': 'Marstek',
  'model': 'Venus E (gen 1 / gen 2)',
  'ha_match': ['venus e', 'venuse'],
  'points': [[0.0, 0.79]],
  'basis': 'ac-ac',
  'confidence': 'low',
  'sources': ['https://www.photovoltaikforum.com/thread/252453-wirkungsgrad-marstek-venud-e-2-0/',
              'https://www.photovoltaikforum.com/thread/241171-marstek-venus-e-c-reiner-ac-speicher/?pageNo=242'],
  'note': 'Power unspecified (null) - mixed real-world operation. Match AFTER the Venus E 3.0 and Venus E Mini '
          "entries since 'venus e' is a substring of both. No credible data found for Venus C (same platform, likely "
          'similar) or Venus D.'},
 {'manufacturer': 'Marstek',
  'model': 'Venus E Mini',
  'ha_match': ['venus e mini', 'venuse mini'],
  'points': [[0.0, 0.8]],
  'basis': 'ac-ac',
  'confidence': 'medium',
  'sources': ['https://www.homeandsmart.de/marstek-venus-e-mini-test-869936'],
  'note': 'Full-cycle AC meter measurement; charge/discharge power not stated.'},
 {'manufacturer': 'HomeWizard',
  'model': 'Plug-In Battery (HWE-BAT)',
  'ha_match': ['homewizard plug-in battery', 'plug-in battery', 'hwe-bat'],
  'points': [[0.0, 0.75]],
  'basis': 'ac-ac',
  'confidence': 'medium',
  'sources': ['https://www.test-aankoop.be/woning-energie/hernieuwbare-energie/nieuws/plug-and-play-thuisbatterij-homewizard',
              'https://id.nl/energie-en-klimaat/elektriciteit/batterijen/review-homewizard-plug-in-battery-supereenvoudig-in-gebruik-maar-ook-beperkt',
              'https://helpdesk.homewizard.com/en/articles/13399903-why-is-my-plug-in-battery-less-efficient-in-winter'],
  'note': 'Max 800 W unit; power of the 75% test not stated. HA homewizard integration model string guessed '
          "('Plug-In Battery')."},
 {'manufacturer': 'Sessy',
  'model': 'Sessy 5 kWh',
  'ha_match': ['sessy'],
  'points': [[0.0, 0.8]],
  'basis': 'ac-ac',
  'confidence': 'low',
  'sources': ['https://community.homey.app/t/app-pro-sessy-thuisbatterij-nl/78156?page=21'],
  'note': 'Spread 76-85%; users report much worse efficiency at low power (zero-export mode). HA string guessed.'},
 {'manufacturer': 'Anker',
  'model': 'SOLIX Solarbank Max AC (A17E2)',
  'ha_match': ['solarbank max ac', 'a17e2'],
  'points': [[0.0, 0.85]],
  'basis': 'ac-ac',
  'confidence': 'low',
  'sources': ['https://id.nl/energie-en-klimaat/elektriciteit/batterijen/review-anker-solix-solarbank-max-ac-richting-0-op-de-meter'],
  'note': 'Tweakers also tested it but its pages could not be retrieved. Anker had not published an RTE at launch. '
          'Model code A17E2 from Anker product URLs; HA anker_solix string guessed.'},
 {'manufacturer': 'Anker',
  'model': 'SOLIX S2000',
  'ha_match': ['solix s2000'],
  'points': [[800.0, 0.773]],
  'basis': 'ac-ac',
  'confidence': 'medium',
  'sources': ['https://techtest.org/ac-batteriespeicher-effizienz-8-modelle-im-round-trip-test/'],
  'note': "Worst of 8 units in techtest's 800 W round-trip test. Mapping of 'S2000' to a Solarbank generation not "
          'verified. No credible numbers found for Solarbank 2 E1600 AC/Pro/Plus or Solarbank 3.'},
 {'manufacturer': 'EcoFlow',
  'model': 'STREAM Ultra X',
  'ha_match': ['stream ultra x', 'stream ultra'],
  'points': [[0.0, 0.79]],
  'basis': 'ac-ac',
  'confidence': 'low',
  'sources': ['https://www.test-aankoop.be/woning-energie/hernieuwbare-energie/nieuws/beste-plug-and-play-thuisbatterijen',
              'https://www.bright.nl/nieuws/2151597/plug-in-thuisbatterijen-tot-op-het-bot-getest-een-opvallende-verliezer.html'],
  'note': "0.79 approximates 'just under 80%'; exact value paywalled. Applying to STREAM Ultra (non-X) and AC Pro is "
          'extrapolation. Tweakers found STREAM AC 5000 worse (number not retrievable).'},
 {'manufacturer': 'Jackery',
  'model': 'SolarVault 3 Pro Max AC',
  'ha_match': ['solarvault 3', 'solarvault'],
  'points': [[800.0, 0.801]],
  'basis': 'ac-ac',
  'confidence': 'medium',
  'sources': ['https://techtest.org/ac-batteriespeicher-effizienz-8-modelle-im-round-trip-test/'],
  'note': 'Extra (not in requested list). 800 W output.'},
 {'manufacturer': 'Solakon',
  'model': 'ONE',
  'ha_match': ['solakon'],
  'points': [[800.0, 0.81]],
  'basis': 'ac-ac',
  'confidence': 'medium',
  'sources': ['https://techtest.org/ac-batteriespeicher-effizienz-8-modelle-im-round-trip-test/'],
  'note': 'Extra (not in requested list). 800 W output.'},
 {'manufacturer': 'GoodWe',
  'model': 'ESA Athena S3',
  'ha_match': ['athena s3', 'esa athena'],
  'points': [[800.0, 0.799]],
  'basis': 'ac-ac',
  'confidence': 'medium',
  'sources': ['https://techtest.org/ac-batteriespeicher-effizienz-8-modelle-im-round-trip-test/'],
  'note': 'Extra (not in requested list). 800 W output.'},
 {'manufacturer': 'Maxxisun',
  'model': 'Maxxicharge M-5.0 V2+',
  'ha_match': ['maxxicharge'],
  'points': [[800.0, 0.781]],
  'basis': 'ac-ac',
  'confidence': 'medium',
  'sources': ['https://techtest.org/ac-batteriespeicher-effizienz-8-modelle-im-round-trip-test/'],
  'note': 'Extra (not in requested list). 800 W output. Manufacturer name guessed.'},
 {'manufacturer': 'Tesla',
  'model': 'Powerwall 2',
  'ha_match': ['powerwall 2', 'powerwall2'],
  'points': [[3300.0, 0.9]],
  'basis': 'ac-ac',
  'confidence': 'medium',
  'sources': ['https://service.tesla.com/docs/Public/Energy/Powerwall/Powerwall-2-Backup-Gateway-2-Installation-Manual-NA-EN/GUID-05D2F038-D8E2-45AF-9F8C-7A3076858433.html',
              'https://teslamotorsclub.com/tmc/threads/understanding-powerwall-roundtrip-efficiency.235862/'],
  'note': 'Datasheet point; field reports ~86.5-88.7% overall incl. standby. HA powerwall integration model e.g. '
          "'PowerWall 2 (...)'."},
 {'manufacturer': 'Tesla',
  'model': 'Powerwall 3',
  'ha_match': ['powerwall 3', 'powerwall3'],
  'points': [[3300.0, 0.89]],
  'basis': 'derived',
  'confidence': 'low',
  'sources': ['https://digitalassets.tesla.com/tesla-contents/image/upload/powerwall-3-datasheet-na-en.pdf'],
  'note': 'Not AC-to-AC: path starts at PV DC. AC grid-charge round trip is likely a bit lower. No independent AC-AC '
          'data found.'},
 {'manufacturer': 'Enphase',
  'model': 'IQ Battery 5P',
  'ha_match': ['iq battery 5p', 'iq battery', 'encharge'],
  'points': [[1920.0, 0.9]],
  'basis': 'ac-ac',
  'confidence': 'medium',
  'sources': ['https://www.pluginsolar.co.uk/wp-content/uploads/2023/10/Enphase-Battery-5P-Datasheet.pdf'],
  'note': '50% of 3.84 kW continuous = ~1.92 kW. HA enphase_envoy model strings guessed.'},
 {'manufacturer': 'Victron Energy',
  'model': 'ESS (MultiPlus-II + LiFePO4)',
  'ha_match': ['multiplus-ii', 'multiplus ii', 'multiplus'],
  'points': [[0.0, 0.78]],
  'basis': 'ac-ac',
  'confidence': 'medium',
  'sources': ['https://community.victronenergy.com/t/multiplus-ii-48-5000-70-charge-discharge-efficiency-in-ess-mode/58475',
              'https://communityarchive.victronenergy.com/questions/167574/ess-system-overall-efficiency-ac-battery-ac-round.html'],
  'note': 'Real-world incl. idle consumption (~20-30 W MultiPlus idle) and low-power operation; conversion-only at '
          'mid power is higher. Per-power curves exist only as images.'},
 {'manufacturer': 'sonnen',
  'model': 'eco 10',
  'ha_match': ['sonnen eco', 'sonnenbatterie eco'],
  'points': [[0.0, 0.816]],
  'basis': 'ac-ac',
  'confidence': 'low',
  'sources': ['https://www.energysage.com/equipment/solar-batteries/sonnen-inc/eco-10-b0fed748/'],
  'note': "Older model; not verified against sonnen's own datasheet. No number found for sonnenBatterie 10 "
          'performance.'}]


def find_model(text: str | None) -> dict | None:
    """The entry with a piece that occurs in ``text`` (manufacturer and model, any case); the longest piece wins."""
    if not text:
        return None
    low = re.sub(r"[\s_]+", " ", text.lower())
    best, best_len = None, 0
    for m in MODELS:
        for pattern in m.get("ha_match") or []:
            p = re.sub(r"[\s_]+", " ", pattern.lower()).strip()
            if p and p in low and len(p) > best_len:
                best, best_len = m, len(p)
    return best
