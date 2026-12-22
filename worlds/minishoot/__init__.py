from typing import Any, Dict, List, TextIO
from BaseClasses import CollectionState, Item, ItemClassification, Location, Region, Tutorial
from Fill import fill_restrictive
from worlds.generic.Rules import set_rule
from worlds.minishoot.options import MinishootOptions
from .pool import MinishootPool
from .rules import simple_parse
from .items import MinishootItemData, item_name_to_id, item_table
from .locations import location_name_to_id, location_table
from .events import event_name_to_id, event_names_by_type, event_table, MinishootEventType
from .regions import region_table
from .transitions import transition_table
from .dungeons import dungeon_reward_location_mapping, get_dungeon_for_item, get_dungeons
from .zones import zone_table
from worlds.AutoWorld import WebWorld, World

class MinishootWeb(WebWorld):
    tutorials = [
        Tutorial(
            tutorial_name="Multiworld Setup Guide",
            description="A guide to setting up the Minishoot' Adventure Randomizer for Archipelago multiworld games.",
            language="English",
            file_name="setup_en.md",
            link="setup/en",
            authors=["TheNouillet"]
        )
    ]
    theme = "grass"
    game = "Minishoot Adventures"

class MinishootItem(Item):
    game: str = "Minishoot Adventures"

class MinishootLocation(Location):
    game: str = "Minishoot Adventures"

class MinishootWorld(World):
    """
    Fly into a charming handcrafted world and go on an adventure that mixes up open exploration with crispy twin-stick shooter action. Fight your way from the shiny overworld to the deepest caves, improve your ship and overcome the dungeons' bosses to rescue your friends!
    """
    game = "Minishoot Adventures"
    web = MinishootWeb()
    options: MinishootOptions
    options_dataclass = MinishootOptions

    # Event items are addressable (see create_event), so their IDs must be in the world's item_name_to_id.
    item_name_to_id = {**item_name_to_id, **event_name_to_id}
    # Event locations are addressable so the client can report event achievements as checks.
    location_name_to_id = {**location_name_to_id, **event_name_to_id}

    # This version is checked in the client to ensure that the client and the server are on the same page feature-wise.
    # The client will throw an error to the player if the server is on a different version.
    # This is to avoid issues where a player would use a client with a different version than the APWorld.
    ap_world_version = "0.7.0"

    def generate_early(self) -> None:
        # Merchants whose shop is gated behind a bounty in "Bounties" shop mode.
        # Keys must match the merchant names used in rules.py (can_buy_from_* conditions).
        merchants = ["Blacksmith", "Bush Merchant", "Frogger Merchant", "Jar Merchant", "Town Merchant"]

        self.merchant_bounties: Dict[str, str] = {}
        if self.options.shop_mode == "bounties":
            # Bounties are randomly picked among events that are not completion goals.
            bounty_candidates = sorted(
                event_names_by_type[MinishootEventType.Boss] + event_names_by_type[MinishootEventType.Encounter]
            )
            bounties = self.random.sample(bounty_candidates, len(merchants))
            self.random.shuffle(merchants)
            self.merchant_bounties = dict(zip(merchants, bounties))

    def write_spoiler_header(self, spoiler_handle: TextIO) -> None:
        # Only the in-game description is shown, as it is what the player reads in the game itself.
        if self.options.shop_mode == "bounties":
            spoiler_handle.write("\nMerchant Bounties:\n")
            for merchant, bounty in sorted(self.merchant_bounties.items()):
                spoiler_handle.write(f"{merchant}: {event_table[bounty].ingame_description}\n")

    def create_item(self, name: str) -> MinishootItem:
        # Events are in the world's item_name_to_id (see above), so create_item must handle them too.
        if name in event_table:
            return self.create_event(name)
        if name not in item_table:
            raise ValueError(f"Could not find item {name} in item table")
        item_data = item_table[name]
        item = MinishootItem(name, item_data.classification, self.item_name_to_id[name], self.player)
        if item.name == "Progressive Cannon" and self.options.ignore_cannon_level_requirements:
            item.classification = ItemClassification.useful

        return item

    def create_regions(self) -> None:
        menu_region: Region = Region("Menu", self.player, self.multiworld)
        self.multiworld.regions.append(menu_region)

        randomized_pools = self.get_randomized_pools()

        for region_name, data in region_table.items():
            region: Region = Region(region_name, self.player, self.multiworld)
            for location_name in data.locations:
                if location_name != '' and location_name in location_table:
                    location = MinishootLocation(
                        self.player,
                        location_name,
                        location_name_to_id[location_name],
                        region
                    )
                    if location_table[location_name].pool not in randomized_pools:
                        location.show_in_spoiler = False
                    region.locations.append(location)

            self.multiworld.regions.append(region)

        menu_region.add_exits({"Starting Grotto - Lake": "Start Transition"})

        for region_name, data in region_table.items():
            region = self.multiworld.get_region(region_name, self.player)
            exits: Dict[str, str] = {}
            for transition_name in data.outgoing_transitions:
                if transition_name != '':
                    transition_data = transition_table[transition_name]
                    exits[transition_data.destination] = transition_name

            region.add_exits(exits)

        self.create_event_locations()

        if self.options.completion_goals == "spirit_tower":
            spirit_tower_victory_location = self.multiworld.get_location("Spirit Tower - Item", self.player)
            spirit_tower_victory_location.place_locked_item(self.try_create_item("Golden Crystal Heart"))

        self.multiworld.completion_condition[self.player] = lambda state: self.completion_condition(state)
    
    def create_event_locations(self) -> None:
        # Events represent in-game achievements (boss defeated for example) which the logic can then depend on.
        for event_data in event_table.values():
            region = self.multiworld.get_region(event_data.region, self.player)
            event_location = MinishootLocation(self.player, event_data.name, event_name_to_id[event_data.name], region)
            event_location.place_locked_item(self.create_event(event_data.name))
            region.locations.append(event_location)

    def create_event(self, name: str) -> MinishootItem:
        # Event locations are addressable (see location_name_to_id), so the event "items" need a matching
        # item code: the archipelago server requires int-addressed locations to hold coded items.
        return MinishootItem(name, ItemClassification.progression, event_name_to_id[name], self.player)

    def completion_condition(self, state: CollectionState) -> bool:
        if self.options.completion_goals == "dungeon_5":
            return state.has("Dungeon 5 boss beaten", self.player)
        elif self.options.completion_goals == "snow":
            return state.has("Unchosen beaten at Snow", self.player)
        elif self.options.completion_goals == "dungeon_5_and_snow":
            return state.has("Dungeon 5 boss beaten", self.player) and state.has("Unchosen beaten at Snow", self.player)
        elif self.options.completion_goals == "spirit_tower":
            return state.has("Golden Crystal Heart", self.player)
        else:
            return False

    def get_randomized_pools(self) -> List[MinishootPool]:
        randomized_pools = [MinishootPool.default, MinishootPool.dungeon_small_key, MinishootPool.dungeon_big_key, MinishootPool.dungeon_reward]
        if self.options.shuffle_npcs:
            randomized_pools.append(MinishootPool.npc)
        if self.options.shuffle_xp_shards:
            randomized_pools.append(MinishootPool.xp_crystals)
        if self.options.shuffle_scarabs:
            randomized_pools.append(MinishootPool.scarab)
        if self.options.shuffle_spirits:
            randomized_pools.append(MinishootPool.spirit)
        if self.options.shuffle_merchants:
            randomized_pools.append(MinishootPool.merchant_npc)

        return randomized_pools
    
    def get_ignored_items(self) -> List[str]:
        return [
            "Abyss Map", # Replaced
            "Beach Map", # Replaced
            "Blue Forest Map", # Replaced
            "Desert Map", # Replaced
            "Green Map", # Replaced
            "Junkyard Map", # Replaced
            "Sunken City Map", # Replaced
            "Swamp Map", # Replaced
            "Ancient Astrolabe",
            "Compass",
            "Explorer"
        ]

    def get_fallback_items(self) -> List[str]:
        fallback_items = ["Super Crystals x2", "Super Crystals x5", "Super Crystals x10", "Super Crystals x15"]
        if self.options.add_trap_items:
            fallback_items += ["Primordial Scarab Dialog"] * 2

        return fallback_items
    
    def get_filler_item_name(self) -> str:
        return self.random.choice(self.get_fallback_items())

    def try_create_item(self, item_name: str) -> MinishootItem:
        name = False
        # Replacements depending on seed options.
        if self.options.progressive_dash.value == 1 and item_name in ["Dash", "Spirit Dash"]:
            name = "Progressive Dash"
        if self.options.progressive_boost.value == 1 and item_name in ["Boost", "Advanced Energy"]:
            name = "Progressive Boost"
        if self.options.progressive_powers.value == 1:
            if item_name in ["Power of protection", "Idol of protection"]:
                name = "Progressive Power of protection"
            elif item_name in ["Power of time", "Idol of time"]:
                name = "Progressive Power of time"
            elif item_name in ["Power of spirits", "Idol of spirits"]:
                name = "Progressive Power of spirits"
        if self.options.split_surf.value:
            # We replace the Surf item and 4 other ignored items with 5 different Surf items, one for each water type.
            if item_name == "Surf":
                name = "Clean Surf"
            elif item_name == "Abyss Map":
                name = "Spirit Surf"
            elif item_name == "Beach Map":
                name = "Dirty Surf"
            elif item_name == "Blue Forest Map":
                name = "Void Surf"
            elif item_name == "Desert Map":
                name = "Golden Surf"
        if self.options.split_supershot.value:
            if item_name == "Supershot":
                name = "Blastshot"
            elif item_name == "Green Map":
                name = "Flameshot"
        if self.options.shop_mode.value == 1:
            # Wallet mode
            if item_name in ["Junkyard Map", "Sunken City Map"]:
                name = "Progressive Wallet"

        # Default behavior: if the item is ignored, we replace it with a filler item. If the item is not ignored, we create it normally.
        if not name:
            name = self.get_filler_item_name() if item_name in self.get_ignored_items() else item_name
        
        return self.create_item(name)

    def create_items(self) -> None:
        minishoot_items: List[MinishootItem] = []

        randomized_pools = self.get_randomized_pools()

        self.pre_fill_items: List[MinishootItem] = []
        self.pre_fill_small_key_item_datas_by_dungeons: Dict[str, List[MinishootItemData]] = {
            dungeon_name: [] for dungeon_name in get_dungeons()
        }
        self.pre_fill_item_datas_by_dungeons: Dict[str, List[MinishootItemData]] = {
            dungeon_name: [] for dungeon_name in get_dungeons()
        }

        for item_name, data in item_table.items():
            quantity = data.quantity_in_item_pool
            if item_name == "Progressive Cannon":
                quantity -= 1 # The plugin will add the first cannon level automatically.
            if item_name == "Swamp Map" and self.options.completion_goals == "spirit_tower":
                quantity -= 1 # We remove the Swamp Map to make room for the Golden Crystal Heart.
            if self.options.use_key_rings and data.pool == MinishootPool.dungeon_small_key:
                if "Key Ring" in item_name:
                    # One key ring per dungeon.
                    quantity = 1
                else:
                    # Replace the dungeon small keys with filler items. The last key of each dungeon is
                    # compensated by the key ring, which is added to the pool separately.
                    for _ in range(quantity - 1):
                        minishoot_items.append(self.try_create_item(self.get_filler_item_name()))
                    continue
            for i in range(0, quantity):
                # For dungeon rewards, place them in the vanilla locations.
                if data.pool == MinishootPool.dungeon_reward:
                    location = self.multiworld.get_location(dungeon_reward_location_mapping[item_name], self.player)
                    if not location:
                        raise ValueError(f"Could not find location for dungeon reward {item_name}")
                    location.place_locked_item(self.try_create_item(item_name))
                # For dungeon keys, place them in the appropriate dungeon (if not shuffled).
                elif data.pool == MinishootPool.dungeon_small_key and not self.options.shuffle_small_keys:
                    dungeon = get_dungeon_for_item(item_name)

                    if not dungeon:
                        raise ValueError(f"Could not find dungeon for key {item_name}")
                    self.pre_fill_small_key_item_datas_by_dungeons[dungeon].append(data)
                    self.pre_fill_items.append(self.try_create_item(item_name))
                elif data.pool == MinishootPool.dungeon_big_key and not self.options.shuffle_boss_keys:
                    dungeon = get_dungeon_for_item(item_name)

                    if not dungeon:
                        raise ValueError(f"Could not find dungeon for key {item_name}")
                    self.pre_fill_item_datas_by_dungeons[dungeon].append(data)
                    self.pre_fill_items.append(self.try_create_item(item_name))
                # For other items, place them in the multiworld item pool.
                elif data.pool in randomized_pools:
                    minishoot_item: MinishootItem = self.try_create_item(item_name)
                    minishoot_items.append(minishoot_item)
            # We add one filler item to compensate for the cannon level that is added automatically.
            if item_name == "Progressive Cannon":
                minishoot_item: MinishootItem = self.try_create_item(self.get_filler_item_name())
                minishoot_items.append(minishoot_item)
                    
        for location_name, data in location_table.items():
            if data.pool not in randomized_pools and data.pool != MinishootPool.goal:
                location = self.multiworld.get_location(location_name, self.player)
                if not location:
                    raise ValueError(f"Could not find location {location_name}")
                location.place_locked_item(self.try_create_item(data.vanilla_item_name))

        self.itempool = minishoot_items
        self.multiworld.itempool += minishoot_items

    def set_rules(self) -> None:
        player = self.player

        for transition_name, data in transition_table.items():
            self.multiworld.get_entrance(transition_name, player).access_rule = \
                lambda state, rule=data.logic_rule: simple_parse(rule, state, self)
            
        for location_name, data in location_table.items():
            location = self.multiworld.get_location(location_name, player)
            set_rule(location,
                lambda state, rule=data.logic_rule: simple_parse(rule, state, self)
            )

        for event_data in event_table.values():
            set_rule(self.multiworld.get_location(event_data.name, player),
                lambda state, rule=event_data.logic_rule: simple_parse(rule, state, self)
            )
            

    def get_pre_fill_items(self):
        return self.pre_fill_items
    
    def get_locations(self):
        return self.multiworld.get_locations(self.player)

    def pre_fill(self) -> None:

        def prefill_state(base_state):
            state = base_state.copy()
            for item in self.get_pre_fill_items():
                self.collect(state, item)
            state.sweep_for_advancements(locations=self.get_locations())
            return state
        
        randomized_pools = self.get_randomized_pools()

        # Set up initial state
        state = CollectionState(self.multiworld)
        for item in self.itempool:
            self.collect(state, item)
        state.sweep_for_advancements(locations=self.get_locations())

        for dungeon in get_dungeons():
            # Pre-fill dungeon with small keys first, then with other items.
            small_key_item_datas = self.pre_fill_small_key_item_datas_by_dungeons[dungeon]
            dungeon_item_datas = self.pre_fill_item_datas_by_dungeons[dungeon]
            item_datas = small_key_item_datas + dungeon_item_datas
            if not item_datas:
                continue

            dungeon_zone = zone_table[dungeon]
            dungeon_locations  = []
            for location_name in dungeon_zone.locations:
                location_data = location_table[location_name]
                if location_data.pool in randomized_pools and location_data.pool != MinishootPool.dungeon_reward:
                    dungeon_locations.append(self.multiworld.get_location(location_name, self.player))

            dungeon_items: List[MinishootItem] = [self.try_create_item(item_data.name) for item_data in item_datas]
            if not dungeon_items or not dungeon_locations:
                continue
            for item in dungeon_items:
                self.pre_fill_items.remove(item)

            self.multiworld.random.shuffle(dungeon_locations)
            fill_restrictive(
                multiworld=self.multiworld,
                base_state=prefill_state(state),
                locations=dungeon_locations,
                item_pool=dungeon_items,
                single_player_placement=True,
                lock=True,
                allow_partial=False,
                name="Minishoot Dungeon Pre-fill",
            )

    def generate_basic(self) -> None:
        # Locations from pools that are not randomized hold their vanilla item and are never
        # sendable : convert them to events so that logic treats their items as in-logic once
        # the location is reachable. This must happen during generate_basic (not pre_fill) so
        # that the Archipelago Universal Tracker, which only replays generation steps up to
        # generate_basic when regenerating the world from a yaml, sees the same layout.
        for loc in self.get_locations():
            if loc.address is not None and not loc.show_in_spoiler:
                loc.address = None

    def interpret_slot_data(self, slot_data: Dict[str, Any]) -> None:
        # merchant_bounties is randomized per seed in generate_early.
        # When the Universal Tracker regenerates the world from the yaml with a different seed, the
        # regenerated mapping would not match the one actually used to fill the multiworld.
        # Sync it back from the slot data so the shop rules evaluate the same bounty items.
        # Returns None : no world regeneration is needed, the can_buy_from rules read
        # merchant_bounties lazily at rule-evaluation time.
        bounties = slot_data.get("merchant_bounties")
        if bounties:
            self.merchant_bounties = dict(bounties)
        return None

    def post_fill(self) -> None:
        # Fill the remaining locations with filler items.
        for location in self.multiworld.get_unfilled_locations(self.player):
            location.place_locked_item(self.try_create_item(self.get_filler_item_name()))
            
    def fill_slot_data(self) -> Dict[str, Any]:
        slot_data: Dict[str, Any] = {
            "shuffle_npcs": self.options.shuffle_npcs.value,
            "shuffle_scarabs": self.options.shuffle_scarabs.value,
            "shuffle_spirits": self.options.shuffle_spirits.value,
            "shuffle_xp_shards": self.options.shuffle_xp_shards.value,
            "shuffle_small_keys": self.options.shuffle_small_keys.value,
            "shuffle_boss_keys": self.options.shuffle_boss_keys.value,
            "use_key_rings": self.options.use_key_rings.value,
            "shuffle_merchants": self.options.shuffle_merchants.value,
            "shop_mode": self.options.shop_mode.value,
            "merchant_bounties": self.merchant_bounties,
            "add_trap_items": self.options.add_trap_items.value,
            "trap_items_appearance": self.options.trap_items_appearance.value,
            "shop_cost_modifier": self.options.shop_cost_modifier.value,
            "scarab_items_cost": self.options.scarab_items_cost.value,
            "spirit_tower_requirement": self.options.spirit_tower_requirement.value,
            "show_archipelago_item_category": self.options.show_archipelago_item_category.value,
            "blocked_forest": self.options.blocked_forest.value,
            "ignore_cannon_level_requirements": self.options.ignore_cannon_level_requirements.value,
            "boostless_springboards": self.options.boostless_springboards.value,
            "boostless_spirit_races": self.options.boostless_spirit_races.value,
            "boostless_torch_races": self.options.boostless_torch_races.value,
            "enable_primordial_crystal_logic": self.options.enable_primordial_crystal_logic.value,
            "primordial_crystal_activation_threshold": self.options.primordial_crystal_activation_threshold.value,
            "progressive_dash": self.options.progressive_dash.value,
            "progressive_boost": self.options.progressive_boost.value,
            "progressive_powers": self.options.progressive_powers.value,
            "split_surf": self.options.split_surf.value,
            "split_supershot": self.options.split_supershot.value,
            "dashless_gaps": self.options.dashless_gaps.value,
            "completion_goals": self.options.completion_goals.value,
            "ap_world_version": self.ap_world_version
        }

        return slot_data
