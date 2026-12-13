from dataclasses import asdict, dataclass
from http.server import BaseHTTPRequestHandler, HTTPServer
import json
import os
import random

try:
  from google import genai
except ImportError:
  genai = None


@dataclass
class Species:
  id: str
  ancestor_id: str | None
  origin_epoch: int
  name: str
  biome: str  # "ocean", "land", "polar"
  diet: str  # "photosynthetic", "herbivore", "carnivore"
  size: float
  heat_tolerance: float
  insulation: float
  speed: float
  population: int
  extinct_epoch: int | None = None
  extinction_cause: str | None = None


SCENARIOS = {
    "earthlike": {
        "label": "Temperate Ocean World",
        "temp": 26.0,
        "oxygen": 8.0,
        "energy": 3,
        "intro": "Balanced primordial oceans stabilize at 26.0°C.",
        "species": [
            (
                "SP-001",
                "Cyanomat",
                "ocean",
                "photosynthetic",
                0.2,
                28.0,
                0.1,
                0.0,
                5000,
            ),
            (
                "SP-002",
                "Trilomite",
                "ocean",
                "herbivore",
                0.4,
                25.0,
                0.2,
                0.3,
                1200,
            ),
        ],
    },
    "frozen": {
        "label": "Frozen Ice-Moon",
        "temp": -6.0,
        "oxygen": 6.0,
        "energy": 4,
        "intro": "Sub-glacial vents warm a bitter -6.0°C ice-covered sea.",
        "species": [
            (
                "SP-001",
                "Cryoalgae",
                "polar",
                "photosynthetic",
                0.3,
                0.0,
                0.7,
                0.0,
                4500,
            ),
            (
                "SP-002",
                "Glaciopod",
                "polar",
                "herbivore",
                0.8,
                -2.0,
                0.8,
                0.2,
                1100,
            ),
        ],
    },
    "scorched": {
        "label": "Scorched Greenhouse World",
        "temp": 46.0,
        "oxygen": 5.0,
        "energy": 4,
        "intro": "Volcanic clouds trap intense heat across a 46.0°C super-ocean.",
        "species": [
            (
                "SP-001",
                "Thermomat",
                "ocean",
                "photosynthetic",
                0.2,
                48.0,
                0.0,
                0.0,
                4800,
            ),
            (
                "SP-002",
                "Pyrozoa",
                "land",
                "herbivore",
                0.3,
                45.0,
                0.0,
                0.5,
                1100,
            ),
        ],
    },
    "jungle": {
        "label": "High-Oxygen Jungle World",
        "temp": 30.0,
        "oxygen": 24.0,
        "energy": 3,
        "intro": "Dense swamps pump 24% oxygen into a humid 30.0°C atmosphere.",
        "species": [
            (
                "SP-001",
                "Fernspore",
                "land",
                "photosynthetic",
                1.2,
                30.0,
                0.1,
                0.0,
                6500,
            ),
            (
                "SP-002",
                "Megapoda",
                "land",
                "herbivore",
                2.8,
                29.0,
                0.1,
                0.4,
                1400,
            ),
            (
                "SP-003",
                "Velocijaw",
                "land",
                "carnivore",
                2.2,
                30.0,
                0.1,
                0.7,
                450,
            ),
        ],
    },
}


class EvolutionGame:

  def __init__(self):
    self.reset("earthlike")

  def _record_snapshot(self):
    self.history.append({
        "epoch": self.epoch,
        "temp": round(self.global_temp, 1),
        "oxygen": round(self.oxygen_pct, 1),
        "biodiversity": len(self.active_species),
    })

  def _init_milestones(self):
    return [
        {
            "id": "six_species",
            "title": "Biodiversity Boom (6+ active species)",
            "reward_energy": 1,
            "reward_score": 150,
            "completed": False,
        },
        {
            "id": "giant_evolved",
            "title": "Colossus (Evolve size >= 5.0)",
            "reward_energy": 1,
            "reward_score": 200,
            "completed": False,
        },
        {
            "id": "all_biomes",
            "title": "World Colonizer (Ocean, Land & Polar life)",
            "reward_energy": 2,
            "reward_score": 250,
            "completed": False,
        },
        {
            "id": "epoch_25",
            "title": "Half-Billion Mark (Reach Epoch 25)",
            "reward_energy": 1,
            "reward_score": 200,
            "completed": False,
        },
    ]

  def reset(self, scenario: str = "earthlike"):
    if scenario not in SCENARIOS:
      scenario = "earthlike"
    preset = SCENARIOS[scenario]

    self.scenario = scenario
    self.scenario_label = preset["label"]
    self.epoch = 0
    self.max_epochs = 50
    self.global_temp = preset["temp"]
    self.oxygen_pct = preset["oxygen"]
    self.next_temp_drift = round(random.uniform(-1.5, 1.5), 1)
    self.last_catastrophe = None
    self.energy = preset["energy"]
    self.score = 0
    self.game_over = False

    self.active_species = [
        Species(
            id=sp_id,
            ancestor_id=None,
            origin_epoch=0,
            name=name,
            biome=biome,
            diet=diet,
            size=size,
            heat_tolerance=heat_tol,
            insulation=insul,
            speed=speed,
            population=pop,
        )
        for sp_id, name, biome, diet, size, heat_tol, insul, speed, pop in preset[
            "species"
        ]
    ]
    self.species_counter = len(self.active_species)
    self.all_species = list(self.active_species)
    self.milestones = self._init_milestones()
    self.status_message = f"[{preset['label']}] {preset['intro']}"
    self.events_log = [f"Epoch 0 (0M yrs): {preset['intro']}"]
    self.history = []
    self._record_snapshot()
    self.narration = (
        f"Narrator: A new world begins in the {self.scenario_label} at"
        f" {round(self.global_temp, 1)}°C and {round(self.oxygen_pct, 1)}%"
        f" oxygen with {len(self.active_species)} founding species."
    )

  def _lineage_chain(self, sp: Species) -> list[str]:
    by_id = {s.id: s for s in self.all_species}
    chain = []
    curr = sp
    visited = set()
    while curr and curr.id not in visited:
      visited.add(curr.id)
      chain.append(f"{curr.name} ({curr.id})")
      curr = by_id.get(curr.ancestor_id) if curr.ancestor_id else None
    chain.reverse()
    return chain

  def _niche_label(self, sp: Species) -> str:
    if sp.diet == "photosynthetic":
      return "Bloom Producer"
    if sp.diet == "carnivore":
      return "Apex Hunter" if sp.size >= 3.0 or sp.speed >= 0.6 else "Stalker"
    if sp.insulation >= 0.65:
      return "Frost Grazer"
    if sp.size >= 3.0:
      return "Heavy Grazer"
    return "Agile Forager"

  def _biome_temp_offset(self, biome: str) -> float:
    if biome == "polar":
      return -8.0
    if biome == "land":
      return 2.0
    return 0.0

  def _biome_populations(self) -> dict[str, int]:
    totals = {"ocean": 0, "land": 0, "polar": 0}
    for sp in self.active_species:
      if sp.biome in totals:
        totals[sp.biome] += sp.population
    return totals

  def get_state(self):
    active_enriched = []
    for s in self.active_species:
      d = asdict(s)
      d["niche"] = self._niche_label(s)
      d["lineage"] = self._lineage_chain(s)
      active_enriched.append(d)

    extinct_list = []
    for s in self.all_species:
      if s.extinct_epoch is not None:
        extinct_list.append({
            "id": s.id,
            "name": s.name,
            "biome": s.biome,
            "diet": s.diet,
            "origin_epoch": s.origin_epoch,
            "extinct_epoch": s.extinct_epoch,
            "cause": s.extinction_cause or "Ecological decline",
        })

    forecast = (
        "Warming trend"
        if self.next_temp_drift > 0.4
        else ("Cooling trend" if self.next_temp_drift < -0.4 else "Steady drift")
    )

    return {
        "scenario": self.scenario,
        "scenario_label": self.scenario_label,
        "available_scenarios": {k: v["label"] for k, v in SCENARIOS.items()},
        "epoch": self.epoch,
        "max_epochs": self.max_epochs,
        "years_millions": self.epoch * 20,
        "global_temp": round(self.global_temp, 1),
        "oxygen_pct": round(self.oxygen_pct, 1),
        "forecast": f"{forecast} ({self.next_temp_drift:+.1f}°C)",
        "last_catastrophe": self.last_catastrophe,
        "biome_pops": self._biome_populations(),
        "energy": self.energy,
        "score": self.score,
        "game_over": self.game_over,
        "status_message": self.status_message,
        "narration": self.narration,
        "active_species": active_enriched,
        "extinct_species": extinct_list,
        "extinct_count": len(extinct_list),
        "milestones": self.milestones,
        "events_log": self.events_log[-14:],
        "history": self.history,
    }

  def _spawn_mutant(self, parent: Species, bias: str | None = None) -> Species:
    self.species_counter += 1
    new_size = max(
        0.1, min(10.0, round(parent.size * random.uniform(0.75, 1.35), 2))
    )
    new_heat = round(parent.heat_tolerance + random.uniform(-5.0, 5.0), 1)
    new_insul = max(
        0.0, min(1.0, round(parent.insulation + random.uniform(-0.15, 0.15), 2))
    )
    new_speed = max(
        0.0, min(1.0, round(parent.speed + random.uniform(-0.15, 0.15), 2))
    )
    new_diet = parent.diet
    new_biome = parent.biome

    if bias == "insulation":
      new_insul = min(1.0, round(new_insul + 0.3, 2))
      new_heat -= 4.0
    elif bias == "speed":
      new_speed = min(1.0, round(new_speed + 0.3, 2))
    elif bias == "gigantism":
      new_size = min(10.0, round(new_size * 1.6, 2))
    elif bias == "predator":
      new_diet = "carnivore" if parent.diet == "herbivore" else "herbivore"
      new_speed = min(1.0, round(new_speed + 0.2, 2))
    elif bias == "biome":
      biomes = ["ocean", "land", "polar"]
      biomes.remove(parent.biome)
      new_biome = random.choice(biomes)
      if new_biome == "polar":
        new_insul = min(1.0, round(new_insul + 0.25, 2))
    elif random.random() < 0.15:
      if parent.diet == "photosynthetic":
        new_diet = "herbivore"
      elif parent.diet == "herbivore":
        new_diet = "carnivore"

    prefixes = [
        "Aero",
        "Cryo",
        "Pyro",
        "Mega",
        "Veloci",
        "Bronto",
        "Litho",
        "Xeno",
    ]
    suffixes = [
        "saur",
        "pod",
        "morph",
        "don",
        "therium",
        "zoa",
        "gnathus",
        "ptera",
    ]
    auto_name = f"{random.choice(prefixes)}{random.choice(suffixes)}"

    return Species(
        id=f"SP-{self.species_counter:03d}",
        ancestor_id=parent.id,
        origin_epoch=self.epoch,
        name=auto_name,
        biome=new_biome,
        diet=new_diet,
        size=new_size,
        heat_tolerance=new_heat,
        insulation=new_insul,
        speed=new_speed,
        population=max(150, int(parent.population * 0.35)),
    )

  def _check_milestones(self) -> list[str]:
    unlocked = []
    biomes_present = {s.biome for s in self.active_species}
    max_size = max((s.size for s in self.active_species), default=0.0)

    checks = {
        "six_species": len(self.active_species) >= 6,
        "giant_evolved": max_size >= 5.0,
        "all_biomes": {"ocean", "land", "polar"}.issubset(biomes_present),
        "epoch_25": self.epoch >= 25,
    }

    for m in self.milestones:
      if not m["completed"] and checks.get(m["id"]):
        m["completed"] = True
        self.energy = min(6, self.energy + m["reward_energy"])
        self.score += m["reward_score"]
        unlocked.append(
            f"Milestone '{m['title']}' (+{m['reward_energy']} Energy,"
            f" +{m['reward_score']} pts)"
        )
    return unlocked

  def _fallback_narration(self, change_summary: str) -> str:
    top_names = (
        ", ".join(s.name for s in self.active_species[:3]) or "no surviving life"
    )
    return (
        f"Epoch {self.epoch} ({self.epoch * 20}M yrs) — {change_summary} "
        f"Global climate sits at {round(self.global_temp, 1)}°C and"
        f" {round(self.oxygen_pct, 1)}% O2, with {top_names} leading the"
        " biosphere."
    )

  def narrate_change(self, change_summary: str) -> str:
    api_key = os.environ.get("GEMINI_API_KEY")
    if not api_key or genai is None:
      self.narration = self._fallback_narration(change_summary)
      return self.narration

    try:
      client = genai.Client()
      recent_events = self.events_log[-3:]
      species_brief = [
          {
              "id": s.id,
              "name": s.name,
              "biome": s.biome,
              "diet": s.diet,
              "pop": s.population,
              "size": s.size,
              "insulation": s.insulation,
              "speed": s.speed,
          }
          for s in self.active_species
      ]
      prompt = (
          "You are the live documentary narrator for a speculative evolution"
          " game called Sim Log. In 2-3 vivid, clear sentences, narrate WHAT"
          " JUST HAPPENED AND CHANGED this turn—mentioning climate/oxygen"
          " shifts, catastrophes, new mutations, extinctions, or"
          " predator-prey pressure, and how surviving species are adapting.\n\n"
          f"LATEST CHANGE: {change_summary}\n"
          f"RECENT LOG: {json.dumps(recent_events)}\n"
          f"EPOCH: {self.epoch} ({self.epoch * 20}M yrs) | TEMP:"
          f" {round(self.global_temp, 1)}°C | O2: {round(self.oxygen_pct, 1)}%\n"
          f"ACTIVE SPECIES: {json.dumps(species_brief)}"
      )
      response = client.models.generate_content(
          model="gemini-3.8-flash",
          contents=prompt,
      )
      text = (response.text or "").strip()
      self.narration = text if text else self._fallback_narration(change_summary)
    except Exception:
      self.narration = self._fallback_narration(change_summary)

    return self.narration

  def apply_player_action(self, action: str, target_id: str | None = None):
    if self.game_over:
      return "Game is already over. Select a scenario or click Start / Reset World."

    if action == "warm_planet" and self.energy >= 1:
      self.energy -= 1
      self.global_temp += 4.5
      msg = "Player Action: Triggered greenhouse venting (+4.5°C)."
    elif action == "cool_planet" and self.energy >= 1:
      self.energy -= 1
      self.global_temp -= 4.5
      msg = "Player Action: Seeded reflective cloud cover (-4.5°C)."
    elif action == "boost_oxygen" and self.energy >= 1:
      self.energy -= 1
      self.oxygen_pct = min(35.0, self.oxygen_pct + 4.0)
      msg = "Player Action: Fertilized oceanic algae blooms (+4% O2)."
    elif action.startswith("mutate_") and self.energy >= 2:
      if not self.active_species:
        return "No active species to mutate."
      self.energy -= 2
      parent = next(
          (s for s in self.active_species if s.id == target_id),
          random.choice(self.active_species),
      )
      bias = action.replace("mutate_", "")
      child = self._spawn_mutant(parent, bias=bias)
      self.active_species.append(child)
      self.all_species.append(child)
      msg = (
          f"Player Action: Guided {parent.name} -> {child.name} in"
          f" {child.biome} ({bias})!"
      )
    else:
      return "Not enough Evolution Energy for that action."

    self.history[-1] = {
        "epoch": self.epoch,
        "temp": round(self.global_temp, 1),
        "oxygen": round(self.oxygen_pct, 1),
        "biodiversity": len(self.active_species),
    }
    self.events_log.append(f"Epoch {self.epoch}: {msg}")
    self.narrate_change(msg)
    return msg

  def step_epoch(self):
    if self.game_over:
      return

    prev_temp = round(self.global_temp, 1)
    prev_oxy = round(self.oxygen_pct, 1)
    prev_count = len(self.active_species)

    self.epoch += 1
    self.energy = min(6, self.energy + 1)
    self.last_catastrophe = None

    self.global_temp += self.next_temp_drift
    self.next_temp_drift = round(random.uniform(-1.5, 1.5), 1)

    producers_total = sum(
        s.population for s in self.active_species if s.diet == "photosynthetic"
    )
    if producers_total > 1500:
      self.oxygen_pct = min(35.0, self.oxygen_pct + 0.3)

    catastrophe_msg = None
    if random.random() < 0.12:
      cat = random.choice(["Asteroid Impact", "Supervolcano", "Deep Freeze"])
      self.last_catastrophe = cat
      if cat == "Asteroid Impact":
        self.global_temp -= 10.0
        catastrophe_msg = "CATASTROPHE: Asteroid impact! Global temp plunges -10°C."
      elif cat == "Supervolcano":
        self.global_temp += 9.0
        catastrophe_msg = "CATASTROPHE: Supervolcano eruption! Temp spikes +9°C."
      elif cat == "Deep Freeze":
        self.global_temp -= 7.5
        catastrophe_msg = "CATASTROPHE: Glaciation event! Temp drops -7.5°C."

    predation_losses = {s.id: 0 for s in self.active_species}
    for pred in [s for s in self.active_species if s.diet == "carnivore"]:
      prey_pool = [
          s
          for s in self.active_species
          if s.biome == pred.biome and s.diet == "herbivore" and s.population > 60
      ]
      if not prey_pool:
        predation_losses[pred.id] += int(pred.population * 0.25)
        continue

      total_hunted = 0
      for prey in prey_pool:
        speed_edge = max(0.2, 1.0 + (pred.speed - prey.speed))
        size_factor = 0.6 if prey.size > pred.size * 1.8 else 1.0
        hunt_rate = min(0.35, 0.08 * speed_edge * size_factor)
        caught = int(prey.population * hunt_rate)
        predation_losses[prey.id] += caught
        total_hunted += caught

      needed_food = int(pred.population * (0.25 + pred.size * 0.05))
      if total_hunted < needed_food:
        predation_losses[pred.id] += int(pred.population * 0.20)

    survivors = []
    epoch_notes = []

    for sp in self.active_species:
      biome_producers = sum(
          s.population
          for s in self.active_species
          if s.biome == sp.biome and s.diet == "photosynthetic"
      )
      local_temp = self.global_temp + self._biome_temp_offset(sp.biome)
      effective_temp = local_temp + (
          sp.insulation * 15.0 if local_temp < sp.heat_tolerance else 0
      )
      temp_diff = abs(effective_temp - sp.heat_tolerance)

      food_factor = 1.0
      cause = "Ecological decline"
      if sp.diet == "herbivore" and biome_producers < 400:
        food_factor = 0.45
        cause = f"Food shortage in {sp.biome}"

      sp.population -= predation_losses.get(sp.id, 0)

      if temp_diff > 13.0:
        sp.population = int(sp.population * 0.3)
        cause = f"Extreme thermal shock ({round(local_temp, 1)}°C in {sp.biome})"
      elif temp_diff > 7.5:
        sp.population = int(sp.population * 0.75 * food_factor)
        cause = f"Climate & food stress in {sp.biome}"
      else:
        oxy_bonus = 1.18 if (sp.size > 2.5 and self.oxygen_pct > 18.0) else 1.06
        sp.population = min(
            50000, int(sp.population * oxy_bonus * food_factor)
        )

      if sp.population < 60:
        sp.extinct_epoch = self.epoch
        sp.extinction_cause = cause
        epoch_notes.append(f"{sp.name} ({sp.id}) went extinct [{cause}].")
      else:
        survivors.append(sp)
        if len(survivors) < 10 and random.random() < 0.10:
          child = self._spawn_mutant(sp)
          survivors.append(child)
          self.all_species.append(child)
          epoch_notes.append(
              f"{sp.name} branched into {child.name} ({child.biome}/{child.diet})."
          )

    self.active_species = survivors
    self.score += len(self.active_species) * 15
    unlocked = self._check_milestones()
    self._record_snapshot()

    summary = f"Epoch {self.epoch} ({self.epoch * 20}M yrs): "
    if catastrophe_msg:
      summary += catastrophe_msg + " "
    if epoch_notes:
      summary += " ".join(epoch_notes) + " "
    if unlocked:
      summary += " ".join(unlocked) + " "
    if not catastrophe_msg and not epoch_notes and not unlocked:
      summary += f"Ecosystem stable ({len(self.active_species)} species active)."

    self.events_log.append(summary.strip())
    self.status_message = summary.strip()

    if not self.active_species:
      self.game_over = True
      self.status_message = (
          f"TOTAL EXTINCTION at Epoch {self.epoch}! Final Score: {self.score}"
      )
    elif self.epoch >= self.max_epochs:
      self.game_over = True
      self.score += 500
      self.status_message = (
          f"VICTORY! Your {self.scenario_label} survived 1 Billion Years! Final"
          f" Score: {self.score}"
      )

    delta_desc = (
        f"Temp moved {prev_temp}°C -> {round(self.global_temp, 1)}°C, "
        f"O2 moved {prev_oxy}% -> {round(self.oxygen_pct, 1)}%, "
        f"active species count {prev_count} -> {len(self.active_species)}. "
        f"{summary.strip()}"
    )
    self.narrate_change(delta_desc)

  def ask_gemini_chronicle(self, mode: str = "live"):
    api_key = os.environ.get("GEMINI_API_KEY")
    if not api_key or genai is None:
      return (
          "Gemini API key not detected (set GEMINI_API_KEY in terminal for AI"
          " field notes). Current biosphere has"
          f" {len(self.active_species)} surviving lineages at"
          f" {round(self.global_temp, 1)}°C."
      )

    client = genai.Client()
    state_snapshot = self.get_state()
    if mode == "endgame" or self.game_over:
      prompt = (
          "You are a speculative evolution historian writing a dramatic"
          " end-of-run chronicle for a Sim Log game. Summarize the rise, major"
          " adaptations, biomes, extinctions, and final fate of this world in"
          " 5-6 sentences.\n\n"
          f"FINAL STATE:\n{json.dumps(state_snapshot, indent=2)}"
      )
    else:
      prompt = (
          "You are an in-game evolutionary biologist chronicler. Write a vivid,"
          f" punchy 3-sentence field report on this {self.scenario_label}"
          " and its top surviving species, explaining how their traits, biomes,"
          " and predator-prey dynamics fit the climate.\n\n"
          f"STATE:\n{json.dumps(state_snapshot, indent=2)}"
      )

    response = client.models.generate_content(
        model="gemini-3.8-flash",
        contents=prompt,
    )
    return response.text


GAME = EvolutionGame()


class Handler(BaseHTTPRequestHandler):

  def _send_json(self, payload, status=200):
    body = json.dumps(payload).encode("utf-8")
    self.send_response(status)
    self.send_header("Content-Type", "application/json")
    self.send_header("Content-Length", str(len(body)))
    self.end_headers()
    self.wfile.write(body)

  def do_GET(self):
    if self.path == "/" or self.path == "/index.html":
      with open("index.html", "rb") as f:
        content = f.read()
      self.send_response(200)
      self.send_header("Content-Type", "text/html; charset=utf-8")
      self.send_header("Content-Length", str(len(content)))
      self.end_headers()
      self.wfile.write(content)
    elif self.path == "/api/state":
      self._send_json(GAME.get_state())
    else:
      self.send_error(404)

  def do_POST(self):
    length = int(self.headers.get("Content-Length", 0))
    body = json.loads(self.rfile.read(length).decode("utf-8")) if length else {}

    if self.path == "/api/step":
      GAME.step_epoch()
      self._send_json(GAME.get_state())
    elif self.path == "/api/action":
      msg = GAME.apply_player_action(body.get("action", ""), body.get("target_id"))
      state = GAME.get_state()
      state["status_message"] = msg
      self._send_json(state)
    elif self.path == "/api/reset":
      GAME.reset(body.get("scenario", "earthlike"))
      self._send_json(GAME.get_state())
    elif self.path == "/api/narrate":
      text = GAME.narrate_change(GAME.status_message)
      self._send_json({"narration": text})
    elif self.path == "/api/chronicle":
      text = GAME.ask_gemini_chronicle(body.get("mode", "live"))
      self._send_json({"chronicle": text})
    else:
      self.send_error(404)


if __name__ == "__main__":
  print("Starting Sim Log Game at http://localhost:8000")
  HTTPServer(("127.0.0.1", 8000), Handler).serve_forever()
