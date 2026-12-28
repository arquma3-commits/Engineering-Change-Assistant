"""Generate synthetic PLM data: parts, a multi-level BOM, change requests and test requests.

All names, suppliers and numbers are fictional. The same seed always gives the same files.

    python scripts/generate_data.py            # writes to data/
    python scripts/generate_data.py --out tmp  # writes somewhere else

How the ground truth works: every change request (CR) is generated from an "issue family"
(for example "seal leaks at high temperature"). A test request matches the past CRs from the
same family. Vague CRs are generated from a family too, but they are left out of the expected
matches because a reviewer could not tell from their text what the issue was.
"""
import argparse
import random
from datetime import date, timedelta
from pathlib import Path

import pandas as pd

SEED = 42
N_CHANGE_REQUESTS = 300
N_DUPLICATES = 30
N_VAGUE = 30
N_TEST_REQUESTS = 30
MIN_PER_FAMILY = 4

CR_START, CR_END = date(2022, 1, 1), date(2026, 6, 30)
TEST_START, TEST_END = date(2026, 7, 1), date(2026, 12, 15)
RECENT = date(2025, 7, 1)  # CRs after this date may still be open

DEFAULT_OUT = Path(__file__).resolve().parents[1] / "data"

# --- Part catalogue --------------------------------------------------------------------------

CATEGORIES = {
    "bracket": dict(label="Bracket", code="BR", standard=False, supplier="Alder Sheet Metal",
                    names=["Mounting Bracket", "Support Bracket", "Angle Bracket", "Motor Bracket"],
                    materials=["S235 steel", "S355 steel", "Aluminium 6061"]),
    "housing": dict(label="Housing", code="HS", standard=False, supplier="Birch Foundry",
                    names=["Bearing Housing", "Pump Casing", "Gearbox Housing", "Sensor Housing"],
                    materials=["Cast iron GJL-250", "Aluminium AlSi10Mg", "Stainless steel 1.4408"]),
    "shaft": dict(label="Shaft", code="SH", standard=False, supplier="Cedar Machining",
                  names=["Drive Shaft", "Pump Shaft", "Idler Shaft", "Output Shaft"],
                  materials=["42CrMo4", "C45", "Stainless steel 1.4057"]),
    "bearing": dict(label="Bearing", code="BG", standard=True, supplier="Dogwood Bearings",
                    names=["Ball Bearing 6204", "Ball Bearing 6305", "Roller Bearing NU206",
                           "Angular Contact Bearing 7205"],
                    materials=["100Cr6"]),
    "seal": dict(label="Seal", code="SL", standard=True, supplier="Elm Sealing",
                 names=["O-Ring 40x3", "O-Ring 25x2", "Lip Seal 35x52x7", "Mechanical Seal 30mm"],
                 materials=["NBR", "FKM", "EPDM"]),
    "gasket": dict(label="Gasket", code="GK", standard=True, supplier="Elm Sealing",
                   names=["Flange Gasket DN50", "Flange Gasket DN80", "Cover Gasket", "Housing Gasket"],
                   materials=["Aramid fibre", "Graphite", "PTFE"]),
    "fastener": dict(label="Fastener", code="FS", standard=True, supplier="Fir Fasteners",
                     names=["Hex Bolt M8x25", "Hex Bolt M10x40", "Socket Screw M6x20", "Hex Nut M8"],
                     materials=["Steel 8.8 zinc plated", "Steel 10.9", "Stainless A2-70"]),
    "impeller": dict(label="Impeller", code="IM", standard=False, supplier="Birch Foundry",
                     names=["Impeller 200mm", "Impeller 160mm", "Closed Impeller", "Open Impeller"],
                     materials=["Cast iron GJL-250", "Bronze", "Stainless steel 1.4408"]),
    "motor": dict(label="Motor", code="MT", standard=False, supplier="Ginkgo Motors",
                  names=["Motor 1.5kW", "Motor 4kW", "Motor 7.5kW", "Gear Motor 0.75kW"],
                  materials=["Purchased part (mixed)"]),
    "cable": dict(label="Cable", code="CB", standard=False, supplier="Hazel Electronics",
                  names=["Cable Harness", "Sensor Cable", "Power Cable", "Signal Cable"],
                  materials=["PVC", "PUR"]),
    "pcb": dict(label="PCB", code="PC", standard=False, supplier="Hazel Electronics",
                names=["Control PCB", "Power PCB", "I/O PCB", "Display PCB"],
                materials=["FR4"]),
    "valve": dict(label="Valve", code="VL", standard=False, supplier="Ivy Valves",
                  names=["Check Valve", "Relief Valve", "Solenoid Valve", "Drain Valve"],
                  materials=["Brass", "Stainless steel 1.4401"]),
    "spring": dict(label="Spring", code="SP", standard=True, supplier="Fir Fasteners",
                   names=["Compression Spring", "Tension Spring", "Torsion Spring", "Disc Spring"],
                   materials=["Spring steel EN 10270", "Stainless 1.4310"]),
    "cover": dict(label="Cover", code="CV", standard=False, supplier="Alder Sheet Metal",
                  names=["Cover Plate", "Protective Guard", "Access Panel", "Belt Guard"],
                  materials=["DC01 steel", "Aluminium 5754", "PC/ABS"]),
    "coupling": dict(label="Coupling", code="CP", standard=False, supplier="Cedar Machining",
                     names=["Flexible Coupling", "Jaw Coupling", "Disc Coupling"],
                     materials=["Cast iron + PU insert", "Aluminium + NBR insert"]),
    "sensor": dict(label="Sensor", code="SN", standard=True, supplier="Hazel Electronics",
                   names=["Temperature Sensor", "Pressure Sensor", "Speed Sensor", "Vibration Sensor"],
                   materials=["Purchased part (mixed)"]),
}
ALTERNATE_SUPPLIER = "Juniper Industrial"
STANDARD_PARTS_PER_CATEGORY = 7

PRODUCTS = {
    "Centrifugal Pump CP-200": ["Pump Housing", "Impeller", "Drive", "Control Unit", "Base Frame"],
    "Belt Conveyor BC-50": ["Drive Station", "Belt Tensioner", "Idler Set", "Control Unit", "Support Frame"],
    "Air Compressor AC-75": ["Compressor Block", "Motor", "Cooling", "Control Unit", "Tank Frame"],
}

# Subassembly type -> component categories it is built from.
SUBASSEMBLY_TYPES = {
    "Mounting": ["bracket", "fastener", "spring"],
    "Sealing": ["seal", "gasket", "cover"],
    "Bearing": ["bearing", "shaft", "seal"],
    "Cover": ["cover", "housing", "fastener"],
    "Wiring": ["cable", "sensor", "pcb", "fastener"],
    "Drive": ["motor", "coupling", "shaft"],
    "Fluid": ["impeller", "valve", "seal", "housing"],
    "Fastening": ["fastener", "bracket", "spring"],
    "Sensor": ["sensor", "cable", "bracket"],
}
CONTROL_BOARD_CATEGORIES = ["pcb", "cable", "sensor", "fastener"]

# --- Issue families --------------------------------------------------------------------------
# Index CRs use `titles`/`descriptions`. Test requests use different wording (`test`) on purpose,
# so that search has to cope with synonyms instead of copied phrases.


def family(key, category, reason, titles, descriptions, outcomes, test):
    return dict(key=key, category=category, reason=reason, titles=titles,
                descriptions=descriptions, outcomes=outcomes, test=test)


FAMILIES = [
    family("bracket_crack_vibration", "bracket", "quality",
           ["{name} cracking under vibration", "Cracks found on {name}"],
           ["Fatigue cracks observed on {name} after vibration testing. Crack starts at the bend radius.",
            "Field units show cracked {name} near the weld seam. Suspect vibration fatigue.",
            "{name} fails in endurance run; crack initiates at mounting hole due to cyclic load."],
           ["Increased sheet thickness from 3 mm to 4 mm and added a stiffening rib.",
            "Changed bend radius and added gusset; passed vibration endurance test."],
           ("Fracture at bend of support bracket",
            "Support bracket breaks after long operation at high vibration levels; break line runs along the bend.")),
    family("bracket_hole_misalignment", "bracket", "quality",
           ["Hole position wrong on {name}", "{name} mounting holes misaligned"],
           ["Assembly line cannot fit bolts because the holes on {name} are offset by about 1.5 mm.",
            "Hole pattern on {name} does not match the mating frame; operators ream holes manually.",
            "Tolerance stack-up causes misalignment between {name} and frame holes."],
           ["Changed holes to slotted holes and updated drawing tolerance.",
            "Corrected hole position on drawing; supplier reworked fixture."],
           ("Bolts do not line up on bracket",
            "Fitters report the bracket fixing points sit off-center against the frame, so screws cannot go in without drilling.")),
    family("housing_corrosion", "housing", "quality",
           ["Corrosion on {name}", "{name} rusting in humid environment"],
           ["Red rust visible on {name} after 6 months in coastal installation.",
            "Salt spray test failed for {name}; coating breaks down at edges.",
            "Customer reports corrosion spots on {name} in humid plant."],
           ["Changed coating from wet paint to powder coat with zinc primer.",
            "Switched material to stainless steel for humid environment variants."],
           ("Oxidation on casing at marine site",
            "Casing shows rust patches after use near the sea; surface protection seems insufficient.")),
    family("housing_cost_casting", "housing", "cost",
           ["Cost reduction: cast instead of machine {name}", "Change {name} from machined to die cast"],
           ["{name} is machined from solid block. Die casting would cut unit cost by about 30% at current volumes.",
            "Propose switching {name} to aluminium die casting to reduce machining time.",
            "High machining cost on {name}; evaluate casting with minimal finish machining."],
           ["Moved to die cast housing; new tooling paid back in 14 months.",
            "Implemented sand casting with machined sealing faces."],
           ("Make casing cheaper by using a cast part",
            "Casing is milled from billet which is expensive; suggest a casting process to lower the piece price.")),
    family("shaft_wear", "shaft", "quality",
           ["Wear on {name} at bearing seat", "{name} worn at seal contact"],
           ["Grooves worn into {name} where the lip seal runs.",
            "Bearing seat on {name} shows fretting wear after 2000 hours.",
            "{name} surface hardness too low; wear marks at contact area."],
           ["Added induction hardening on seal running surface.",
            "Added hard chrome sleeve at bearing seat."],
           ("Shaft surface abraded where seal touches",
            "Running track of the drive shaft is scored beneath the lip seal; the surface seems too soft.")),
    family("shaft_tolerance_cost", "shaft", "cost",
           ["Relax tolerance on {name}", "Loosen diameter tolerance of {name}"],
           ["Diameter tolerance h5 on {name} is tighter than needed; supplier quotes high scrap rate.",
            "Grinding needed only because of tight tolerance on {name}. Propose h7.",
            "Tolerance review: {name} fits do not require current precision."],
           ["Changed tolerance to h7 after fit analysis; grinding step removed.",
            "Tolerance relaxed on non-functional diameters only."],
           ("Shaft precision more than needed, expensive grinding",
            "Supplier charges extra for grinding the shaft to a very fine fit; check if a wider fit class is enough.")),
    family("bearing_overheating", "bearing", "quality",
           ["{name} overheating", "High temperature at {name}"],
           ["Bearing temperature exceeds 95 C on {name} during full load.",
            "Thermal camera shows hot spot at {name}; lubricant degrading.",
            "{name} runs hot and grease leaks out; suspect wrong preload."],
           ["Changed to bearing with C3 clearance and high-temperature grease.",
            "Corrected preload and updated assembly instruction."],
           ("Bearing gets too hot under full load",
            "Temperature at the ball bearing climbs past the limit at maximum load; grease breaks down.")),
    family("bearing_noise_transport", "bearing", "quality",
           ["Noise from {name}", "{name} makes grinding noise"],
           ["Customers report humming noise coming from {name} at startup.",
            "Acoustic test fails; noise traced to {name}.",
            "Grinding sound from {name} after transport; possible false brinelling."],
           ["Added transport lock to prevent false brinelling.",
            "Switched to low-noise bearing class."],
           ("Rumbling sound at bearing after shipping",
            "Units arriving at the customer produce a rumble from the bearing; damage from vibration during transport suspected.")),
    family("bearing_discontinued", "bearing", "supplier",
           ["{name} discontinued by supplier", "Supplier stops production of {name}"],
           ["Supplier announced end of production for {name}; last-time buy in 6 months.",
            "{name} will be obsolete; need alternative bearing with same dimensions.",
            "End-of-life notice received for {name}."],
           ["Qualified equivalent bearing from second supplier; drop-in replacement.",
            "Last-time buy placed and alternative qualified."],
           ("Bearing being phased out by vendor",
            "Vendor sent a notice that the ball bearing will no longer be manufactured next year; we need a replacement.")),
    family("seal_leak_high_temp", "seal", "quality",
           ["{name} leaking at high temperature", "Leak at {name} above 100 C"],
           ["{name} leaks when fluid temperature exceeds 100 C. NBR material hardens.",
            "Oil leakage at {name} during hot test run.",
            "Seal material of {name} not suitable for operating temperature; leaks observed."],
           ["Changed seal material from NBR to FKM.",
            "Upgraded to FKM seal and added temperature check to test plan."],
           ("Fluid seepage from O-ring when hot",
            "O-ring lets fluid escape once the medium heats up; the elastomer looks hardened.")),
    family("seal_swelling_coolant", "seal", "quality",
           ["{name} swelling with new coolant", "Chemical compatibility of {name}"],
           ["After switch to new glycol coolant, {name} swells and extrudes.",
            "{name} material not compatible with customer cleaning agent; seal swells.",
            "Swollen {name} found during maintenance; chemical attack suspected."],
           ["Changed to EPDM compound compatible with glycol coolant.",
            "Added chemical compatibility list to operating manual and changed seal compound."],
           ("O-ring grows in size after contact with new fluid",
            "Seal ring expands and gets squeezed out since the plant changed its coolant type.")),
    family("gasket_flange_leak", "gasket", "quality",
           ["{name} leaking at flange", "Flange leak at {name}"],
           ["{name} leaks at flange because bolt torque is not specified.",
            "Leak at {name}; gasket compressed unevenly.",
            "Assembly without torque sequence causes {name} to leak."],
           ["Added torque value and cross pattern sequence to work instruction.",
            "Changed to thicker gasket and specified torque."],
           ("Flange joint drips at the gasket",
            "Joint drips after assembly; gasket squeezed unevenly and workers have no tightening values.")),
    family("gasket_reach_substance", "gasket", "regulatory",
           ["REACH: substance in {name} material", "SVHC declared for {name}"],
           ["Supplier declares SVHC substance above 0.1% in {name} material.",
            "REACH candidate list update affects binder used in {name}.",
            "Compliance check flags {name} for REACH reporting."],
           ["Switched to SVHC-free gasket material; compliance declaration updated.",
            "Supplier changed binder; material re-tested."],
           ("Gasket material contains listed hazardous substance",
            "Compliance team found that the gasket material includes a substance of very high concern; need a compliant alternative.")),
    family("fastener_loosening", "fastener", "quality",
           ["{name} loosening in operation", "Bolts coming loose: {name}"],
           ["{name} found loose after vibration test.",
            "Field service reports {name} loosening; no thread locker used.",
            "Preload loss on {name} due to vibration."],
           ["Added threadlocker and increased tightening torque.",
            "Changed to self-locking nut and wedge lock washer."],
           ("Screws working themselves free",
            "Screw connection loses clamping force after some weeks of running; no locking feature present.")),
    family("fastener_standardize", "fastener", "cost",
           ["Standardize {name}", "Reduce fastener variants: {name}"],
           ["{name} is a special length; replace with standard catalog size.",
            "Too many bolt variants; propose using {name} across all assemblies.",
            "Consolidate {name} with existing standard part to reduce inventory."],
           ["Replaced 6 variants with one standard bolt; inventory reduced.",
            "Standard part adopted; drawings updated."],
           ("Cut number of different screw types",
            "We stock many nearly identical screws; consolidate to one catalog size to save cost.")),
    family("fastener_chromium_coating", "fastener", "regulatory",
           ["Hexavalent chromium coating on {name}", "Cr(VI)-free coating for {name}"],
           ["{name} uses yellow zinc chromate coating with Cr(VI).",
            "RoHS check: Cr(VI) passivation on {name} not allowed.",
            "Customer requires Cr(VI)-free coating for {name}."],
           ["Changed to trivalent passivation (Cr(III)).",
            "Changed coating to zinc flake."],
           ("Remove chromium-6 surface treatment from screws",
            "Screws still have a hexavalent passivation layer which customers no longer accept under RoHS.")),
    family("impeller_cavitation", "impeller", "quality",
           ["Cavitation damage on {name}", "{name} pitting from cavitation"],
           ["Pitting on {name} blades after 1500 hours; cavitation suspected.",
            "Noise and efficiency loss; inspection shows eroded {name}.",
            "{name} shows cavitation erosion at inlet edge."],
           ["Changed impeller material to duplex stainless steel and reworked inlet geometry.",
            "Added NPSH warning to manual and changed blade inlet angle."],
           ("Blades of impeller eroded with small holes",
            "Pump wheel shows pitting on the vanes and the pump got louder; looks like vapour bubble damage.")),
    family("impeller_imbalance", "impeller", "quality",
           ["{name} imbalance causing vibration", "Vibration from unbalanced {name}"],
           ["Vibration levels high; {name} out of balance.",
            "Balancing grade of {name} not met at supplier.",
            "{name} imbalance after casting; balancing step missing."],
           ["Added dynamic balancing to G2.5 at supplier.",
            "Added balancing check to incoming inspection."],
           ("Pump shakes, wheel not balanced",
            "Strong vibration at the pump traced to a rotor wheel that was not balanced properly.")),
    family("motor_overload", "motor", "quality",
           ["{name} overheating trips", "{name} overload tripping"],
           ["{name} trips thermal protection at high ambient temperature.",
            "Motor winding temperature too high on {name}.",
            "{name} undersized for duty cycle; frequent trips."],
           ["Upsized motor to next power rating.",
            "Added external fan and derated duty cycle."],
           ("Drive motor shuts down from heat",
            "Electric motor cuts out by its thermal switch on hot days; it looks undersized for the load.")),
    family("motor_efficiency_class", "motor", "regulatory",
           ["{name} must meet IE3 efficiency", "Efficiency class update for {name}"],
           ["New efficiency regulation requires IE3 for {name}.",
            "{name} is IE2; not allowed for sale in EU after deadline.",
            "Ecodesign requirement affects {name}."],
           ["Replaced with IE3 motor; frame size unchanged.",
            "IE3 motor selected; base plate adapted for longer frame."],
           ("Motor energy class no longer allowed",
            "Our motor only reaches IE2 and upcoming ecodesign rules need higher efficiency.")),
    family("motor_second_source", "motor", "supplier",
           ["Second source for {name}", "Qualify alternative supplier for {name}"],
           ["Single source for {name}; lead time increased to 26 weeks.",
            "Supplier capacity issue for {name}; qualify second source.",
            "Delivery delays on {name}; need alternate vendor."],
           ["Second supplier qualified; mounting dimensions identical.",
            "Alternate motor qualified with adapter flange."],
           ("Motor lead time too long, find another vendor",
            "Only one vendor makes this motor and delivery now takes half a year; propose qualifying another source.")),
    family("cable_chafing", "cable", "safety",
           ["{name} chafing on frame edge", "Insulation damage on {name}"],
           ["{name} rubs against sharp frame edge; insulation worn through.",
            "Chafed {name} found during inspection; risk of short circuit.",
            "Routing of {name} causes abrasion at edge."],
           ["Added edge protection and cable clips; updated routing drawing.",
            "Rerouted harness and added grommet."],
           ("Wire insulation rubbed through at sheet metal edge",
            "Wiring loom is worn where it touches a metal edge; possible short circuit hazard.")),
    family("cable_connector_loose", "cable", "quality",
           ["Connector on {name} disconnects", "Intermittent contact on {name}"],
           ["{name} connector backs out under vibration.",
            "Intermittent signal loss traced to {name} connector.",
            "Connector latch on {name} breaks during assembly."],
           ["Changed to connector with secondary lock.",
            "Added strain relief and locking connector."],
           ("Plug on wiring loom works loose",
            "Signal drops now and then because the harness plug slowly backs out of its socket while running.")),
    family("pcb_component_eol", "pcb", "supplier",
           ["Microcontroller on {name} end of life", "EOL component on {name}"],
           ["Microcontroller used on {name} is end-of-life; last-time buy window closes soon.",
            "Obsolescence notice for voltage regulator on {name}.",
            "{name} needs redesign due to obsolete IC."],
           ["Redesigned board with pin-compatible successor; firmware ported.",
            "Last-time buy for 3 years placed; redesign planned."],
           ("Chip on control board no longer produced",
            "Semiconductor maker announced it will stop making the processor on our controller board; need a successor part.")),
    family("pcb_lead_free", "pcb", "regulatory",
           ["Lead-free solder for {name}", "RoHS: lead in {name}"],
           ["{name} still uses leaded solder; RoHS exemption expires.",
            "RoHS audit flags lead content in {name}.",
            "Move {name} to lead-free soldering process."],
           ["Moved to SAC305 lead-free solder; reliability test passed.",
            "Lead-free process qualified; reflow profile updated."],
           ("Controller board must drop leaded solder",
            "Board assembly still uses tin-lead solder, which will not be allowed once the exemption ends.")),
    family("pcb_moisture", "pcb", "quality",
           ["Condensation failures on {name}", "{name} fails in humid conditions"],
           ["{name} fails in humid conditions; corrosion between pins.",
            "Condensation causes short circuits on {name}.",
            "Field returns of {name} show moisture damage."],
           ["Added conformal coating to board.",
            "Added conformal coating and housing vent."],
           ("Board shorts when moisture condenses",
            "Controller electronics fail in damp plants; traces show corrosion from water droplets.")),
    family("valve_sticking", "valve", "quality",
           ["{name} sticking", "{name} does not close"],
           ["{name} sticks open after long idle periods.",
            "Deposits cause {name} to stick.",
            "{name} fails to reseat; backflow observed."],
           ["Changed spring force and valve seat material.",
            "Added filter upstream and changed seat to PTFE."],
           ("Check valve stays open, causes backflow",
            "Non-return valve hangs in open position after standstill so fluid flows backwards.")),
    family("valve_relief_pressure", "valve", "safety",
           ["Relief pressure of {name} too high", "Pressure relief setting of {name}"],
           ["Set pressure of {name} above vessel design limit.",
            "Safety review: {name} relief capacity insufficient.",
            "{name} opens too late; pressure spike exceeds rating."],
           ["Changed set pressure and fitted certified relief valve.",
            "Resized valve per pressure equipment directive."],
           ("Safety valve opens too late",
            "Overpressure valve setting is above what the tank is rated for; risk of overpressure.")),
    family("spring_fatigue", "spring", "quality",
           ["{name} breaking", "Fatigue failure of {name}"],
           ["{name} breaks after about 50,000 cycles.",
            "Broken {name} found in field returns; fatigue fracture.",
            "{name} loses force and breaks; stress too high."],
           ["Changed wire diameter and added shot peening.",
            "Changed to oil-tempered wire with shot peening."],
           ("Coil spring snaps after many cycles",
            "Compression coil spring fractures in long-term use; stress level likely too high.")),
    family("cover_sharp_edge", "cover", "safety",
           ["Sharp edges on {name}", "Injury risk from {name} edge"],
           ["Operator cut hand on edge of {name}.",
            "{name} edges not deburred; risk of injury.",
            "Safety audit: {name} has sharp corners."],
           ["Added deburring step and edge hem.",
            "Changed to folded edge design."],
           ("Worker cut by metal cover edge",
            "Service technician got a cut from an unfinished edge on the sheet metal panel.")),
    family("cover_interlock", "cover", "safety",
           ["{name} can be removed while running", "Add interlock to {name}"],
           ["{name} can be opened without tools while machine runs.",
            "Machinery directive requires interlock on {name}.",
            "Risk assessment: access to moving parts when {name} removed."],
           ["Added safety interlock switch and tool-only fasteners.",
            "Added interlock and warning label."],
           ("Guard opens without tools during operation",
            "Protective panel can be taken off while parts are moving; needs an interlock to meet machinery safety rules.")),
    family("cover_plastic_cost", "cover", "cost",
           ["Change {name} to plastic", "Cost and weight reduction for {name}"],
           ["Replace steel {name} with injection moulded plastic.",
            "{name} weight reduction proposal; switch to thinner gauge.",
            "Plastic version of {name} would save cost and weight."],
           ["Moved to PC/ABS moulded cover; tooling paid back in 18 months.",
            "Reduced sheet gauge from 2 mm to 1.5 mm."],
           ("Replace metal panel with moulded polymer one",
            "A plastic injection-moulded panel would be lighter and cheaper than the current steel sheet.")),
    family("coupling_misalignment", "coupling", "quality",
           ["{name} failing from misalignment", "Coupling wear on {name}"],
           ["{name} elastomer insert wears quickly due to shaft misalignment.",
            "Misalignment between motor and pump destroys {name}.",
            "{name} insert cracked; alignment out of tolerance."],
           ["Added laser alignment step and alignment tolerances to instruction.",
            "Changed to coupling with higher misalignment tolerance."],
           ("Flexible coupling insert wears out fast",
            "Elastic element of the shaft coupling breaks down early because motor and pump shafts are not aligned.")),
    family("sensor_drift", "sensor", "quality",
           ["{name} reading drifts", "Calibration drift on {name}"],
           ["{name} drifts by 5% after 3 months.",
            "Inaccurate readings from {name}; recalibration needed often.",
            "{name} signal drifts with ambient temperature."],
           ["Changed to sensor with temperature compensation.",
            "Added calibration interval and changed supplier."],
           ("Measurement from sensor wanders off over time",
            "Sensor values become less accurate after a few months and need recalibrating frequently.")),
    family("sensor_supplier_quality", "sensor", "supplier",
           ["Supplier quality issue on {name}", "High reject rate on {name}"],
           ["Incoming inspection rejects 8% of {name}.",
            "Supplier quality problems with {name}; 8D report requested.",
            "Batch of {name} failed functional test."],
           ["Supplier implemented corrective action; reject rate below 0.5%.",
            "Moved to second supplier after failed 8D."],
           ("Many sensors rejected at goods receipt",
            "Lots of incoming sensors fail inspection; the vendor needs to take corrective action.")),
]

VAGUE_TEMPLATES = [
    ("Issue with {name}", "Please check {name}. Problem reported by customer."),
    ("{name} problem", "Not working as expected. See attached photos."),
    ("Change needed on {name}", "Needs update."),
    ("{cat} issue", "Problem found during assembly, details to follow."),
    ("Check {name}", ""),
    ("Improve {name}", "Engineering to review."),
]

CONTEXT_NOTES = [
    "Found during final inspection.", "Reported by field service.", "Raised by assembly line.",
    "Customer complaint.", "Observed in endurance test.", "Seen on several units.",
    "Needed before next production lot.",
]
RISK_NOTES = [
    "Rollout delayed 3 weeks due to tooling change.", "Required supplier re-qualification.",
    "Existing stock had to be scrapped.", "Old and new parts not interchangeable; service kit created.",
    "No issues after implementation.", "Customer approval needed before rollout.",
    "Validation testing took longer than planned.",
]
REJECT_NOTES = ["Rejected: benefit does not justify cost.", "Rejected: could not reproduce issue."]

PRIORITY_WEIGHTS = {  # High, Medium, Low
    "safety": [70, 25, 5], "regulatory": [40, 50, 10], "quality": [30, 50, 20],
    "cost": [5, 45, 50], "supplier": [25, 55, 20],
}


# --- Parts and BOM ---------------------------------------------------------------------------

class PartBuilder:
    def __init__(self, rng):
        self.rng = rng
        self.parts = []
        self.bom = []
        self.counters = {}

    def add_part(self, name, part_type, category="", material="", supplier="In-house"):
        part_id = f"PRT-{1001 + len(self.parts)}"
        if part_type == "product":
            lifecycle = "Released"
        elif part_type == "assembly":
            lifecycle = self.rng.choices(["Released", "In Work"], [90, 10])[0]
        else:
            lifecycle = self.rng.choices(["Released", "In Work", "Obsolete"], [85, 10, 5])[0]
        self.parts.append(dict(part_id=part_id, name=name, type=part_type, category=category,
                               material=material, supplier=supplier, lifecycle_state=lifecycle))
        return part_id

    def add_component(self, category):
        spec = CATEGORIES[category]
        n = self.counters.get(category, 0) + 1
        self.counters[category] = n
        name = f"{self.rng.choice(spec['names'])} {spec['code']}-{n:03d}"
        supplier = spec["supplier"] if self.rng.random() < 0.8 else ALTERNATE_SUPPLIER
        return self.add_part(name, "component", category, self.rng.choice(spec["materials"]), supplier)

    def link(self, parent, child, quantity=1, find_number=None):
        siblings = [row for row in self.bom if row["parent_id"] == parent]
        if any(row["child_id"] == child for row in siblings):
            return
        if find_number is None:
            find_number = 10 * (len(siblings) + 1)
        self.bom.append(dict(parent_id=parent, child_id=child, quantity=quantity, find_number=find_number))


def build_parts_and_bom(rng):
    pb = PartBuilder(rng)
    standard = {cat: [pb.add_component(cat) for _ in range(STANDARD_PARTS_PER_CATEGORY)]
                for cat, spec in CATEGORIES.items() if spec["standard"]}

    def add_components(parent, categories):
        for _ in range(rng.randint(4, 6)):
            cat = rng.choice(categories)
            if cat in standard and rng.random() < 0.5:
                child = rng.choice(standard[cat])  # shared standard part
            else:
                child = pb.add_component(cat)
            quantity = rng.randint(2, 8) if cat == "fastener" else rng.randint(1, 2)
            pb.link(parent, child, quantity)

    # One subassembly shared by all three products.
    control_board = pb.add_part("Control Board Assembly", "assembly")
    add_components(control_board, CONTROL_BOARD_CATEGORIES)

    modules = []  # (level-3 module, its level-1 assembly), candidates for the cycle
    for product_name, l1_bases in PRODUCTS.items():
        code = product_name.split()[-1]
        product = pb.add_part(product_name, "product")
        for base in l1_bases:
            l1 = pb.add_part(f"{base} Assembly {code}", "assembly")
            pb.link(product, l1)
            if base == "Control Unit":
                pb.link(l1, control_board)
                suffixes = rng.sample(["Wiring", "Sensor", "Cover"], 2)
            else:
                suffixes = rng.sample(list(SUBASSEMBLY_TYPES), rng.randint(3, 4))
            for suffix in suffixes:
                l2 = pb.add_part(f"{base} {suffix} Subassembly {code}", "assembly")
                pb.link(l1, l2)
                add_components(l2, SUBASSEMBLY_TYPES[suffix])
                if rng.random() < 0.4:
                    l3 = pb.add_part(f"{base} {suffix} Module {code}", "assembly")
                    pb.link(l2, l3)
                    add_components(l3, SUBASSEMBLY_TYPES[suffix])
                    modules.append((l3, l1))

    # Deliberate data error: a module lists its own top-level assembly as a child.
    # Real BOM exports sometimes contain loops like this; Stage 3 must not loop forever.
    module, top = rng.choice(modules)
    pb.link(module, top, quantity=1, find_number=999)

    missing = set(CATEGORIES) - {p["category"] for p in pb.parts}
    assert not missing, f"categories without parts: {missing}"
    return pb.parts, pb.bom, (module, top)


# --- Change requests -------------------------------------------------------------------------

def random_date(rng, start, end):
    return start + timedelta(days=rng.randint(0, (end - start).days))


def fill(template, part):
    return template.format(name=part["name"], cat=CATEGORIES[part["category"]]["label"])


def with_context(rng, text, reason):
    # "Seen on several units" makes sense for a defect, not for a cost or compliance change.
    if reason in ("quality", "safety") and rng.random() < 0.5:
        return f"{text} {rng.choice(CONTEXT_NOTES)}"
    return text


def pick_priority(rng, reason):
    return rng.choices(["High", "Medium", "Low"], PRIORITY_WEIGHTS[reason])[0]


def make_cr(rng, fam, part, title, description, created):
    return dict(_family=fam["key"], _vague=False, _duplicate_of=None,
                title=fill(title, part), description=with_context(rng, fill(description, part), fam["reason"]),
                part_id=part["part_id"], reason=fam["reason"], priority=pick_priority(rng, fam["reason"]),
                created_date=created)


def set_status(rng, cr, fam):
    if cr["created_date"] >= RECENT:
        status = rng.choices(["Open", "In Review", "Implemented", "Rejected"], [30, 40, 25, 5])[0]
    else:
        status = rng.choices(["Implemented", "Rejected"], [75, 25])[0]

    if status == "Implemented":
        notes = ("Change implemented." if cr["_vague"]
                 else f"{rng.choice(fam['outcomes'])} {rng.choice(RISK_NOTES)}")
    elif status == "Rejected":
        if cr["_vague"]:
            notes = "Rejected: not enough information to act on."
        elif cr["_duplicate_of"] is not None and rng.random() < 0.5:
            notes = "Rejected: duplicate of an earlier request."
        else:
            notes = rng.choice(REJECT_NOTES)
    else:
        notes = ""
    cr["status"], cr["outcome_notes"] = status, notes


def build_change_requests(rng, parts):
    components = {cat: [p for p in parts if p["category"] == cat] for cat in CATEGORIES}
    families = {f["key"]: f for f in FAMILIES}
    n_base = N_CHANGE_REQUESTS - N_DUPLICATES - N_VAGUE

    counts = {key: MIN_PER_FAMILY for key in families}
    for _ in range(n_base - MIN_PER_FAMILY * len(families)):
        counts[rng.choice(FAMILIES)["key"]] += 1

    crs = []
    for fam in FAMILIES:
        for _ in range(counts[fam["key"]]):
            part = rng.choice(components[fam["category"]])
            crs.append(make_cr(rng, fam, part, rng.choice(fam["titles"]), rng.choice(fam["descriptions"]),
                               random_date(rng, CR_START, CR_END)))

    # Near-duplicates: same issue on the same part, raised again later with other wording.
    for original in rng.sample(crs, N_DUPLICATES):
        fam = families[original["_family"]]
        part = next(p for p in parts if p["part_id"] == original["part_id"])
        title = rng.choice([t for t in fam["titles"] if fill(t, part) != original["title"]] or fam["titles"])
        description = rng.choice(fam["descriptions"])
        created = min(original["created_date"] + timedelta(days=rng.randint(3, 90)), CR_END)
        dup = make_cr(rng, fam, part, title, description, created)
        dup["_duplicate_of"] = original
        crs.append(dup)

    # Vague requests: the text alone does not say what the issue is.
    for _ in range(N_VAGUE):
        fam = rng.choice(FAMILIES)
        part = rng.choice(components[fam["category"]])
        title, description = rng.choice(VAGUE_TEMPLATES)
        cr = make_cr(rng, fam, part, title, description, random_date(rng, CR_START, CR_END))
        cr["description"] = fill(description, part)  # no context note
        cr["_vague"] = True
        crs.append(cr)

    for cr in crs:
        set_status(rng, cr, families[cr["_family"]])

    # Number CRs in date order, so a duplicate always gets a higher ID than its original.
    crs.sort(key=lambda cr: cr["created_date"])
    for i, cr in enumerate(crs, start=1):
        cr["cr_id"] = f"CR-{i:04d}"

    # Missing fields, as in real exports.
    for cr in crs:
        if rng.random() < 0.07:
            cr["part_id"] = ""
        if rng.random() < 0.06:
            cr["reason"] = ""
        if rng.random() < 0.04:
            cr["priority"] = ""
    return crs


def build_test_requests(rng, parts, crs):
    components = {cat: [p for p in parts if p["category"] == cat] for cat in CATEGORIES}
    rows = []
    for i, fam in enumerate(rng.sample(FAMILIES, N_TEST_REQUESTS), start=1):
        part = rng.choice(components[fam["category"]])
        expected = sorted(cr["cr_id"] for cr in crs if cr["_family"] == fam["key"] and not cr["_vague"])
        title, description = fam["test"]
        rows.append(dict(tr_id=f"TR-{i:02d}", title=title, description=description,
                         part_id="" if rng.random() < 0.1 else part["part_id"],
                         reason=fam["reason"], priority=pick_priority(rng, fam["reason"]),
                         created_date=random_date(rng, TEST_START, TEST_END).isoformat(),
                         family=fam["key"], expected_matches=";".join(expected)))
    return rows


# --- Main ------------------------------------------------------------------------------------

def generate(out_dir, seed=SEED):
    rng = random.Random(seed)
    parts, bom, cycle_edge = build_parts_and_bom(rng)
    crs = build_change_requests(rng, parts)
    tests = build_test_requests(rng, parts, crs)

    cr_rows = [dict(cr_id=cr["cr_id"], title=cr["title"], description=cr["description"],
                    part_id=cr["part_id"], reason=cr["reason"], priority=cr["priority"],
                    status=cr["status"], created_date=cr["created_date"].isoformat(),
                    outcome_notes=cr["outcome_notes"]) for cr in crs]
    label_rows = [dict(cr_id=cr["cr_id"], family=cr["_family"], is_vague=cr["_vague"],
                       duplicate_of=cr["_duplicate_of"]["cr_id"] if cr["_duplicate_of"] else "")
                  for cr in crs]

    out_dir = Path(out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    tables = {"parts.csv": parts, "bom.csv": bom, "change_requests.csv": cr_rows,
              "cr_labels.csv": label_rows, "test_requests.csv": tests}
    for filename, rows in tables.items():
        pd.DataFrame(rows).to_csv(out_dir / filename, index=False, lineterminator="\n")

    return dict(parts=len(parts), bom_links=len(bom), change_requests=len(cr_rows),
                test_requests=len(tests), cycle_edge=cycle_edge)


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--out", type=Path, default=DEFAULT_OUT, help="output folder (default: data/)")
    parser.add_argument("--seed", type=int, default=SEED)
    args = parser.parse_args()
    summary = generate(args.out, args.seed)
    print(f"Wrote data to {args.out}")
    for key, value in summary.items():
        print(f"  {key}: {value}")


if __name__ == "__main__":
    main()
