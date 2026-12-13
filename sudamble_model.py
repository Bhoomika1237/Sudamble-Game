"""
SUDAMBLE: SUDOKU + SCRAMBLE  -  game model (Mesa + A* AI)
=========================================================

This file contains ONLY the game logic (no UI):

  * Sudoku solution generator
  * Conflict counting
  * A* solver
  * Mesa agents (one per cell) and the Mesa model

The Solara user interface lives in `sudamble_app.py`, which imports from here.

Rules (unchanged from the original game)
----------------------------------------
  * 9x9 Sudoku board, some tiles are fixed (cannot move).
  * You may swap two ADJACENT movable tiles inside the SAME 3x3 box.
  * Goal: reach zero row / column / box conflicts.
  * Rating compares your manual move count against the A* move count.
"""
import heapq
import itertools
import random
import time
from collections import Counter
import mesa
# 1. DIFFICULTY SETTINGS
# ============================================================
LEVELS = ("Easy", "Medium", "Hard")
def get_fixed_count(level):
    return {"Easy": 50, "Medium": 40, "Hard": 30}[level]


def get_scramble_moves(level):
    # Deeper scrambles help prevent puzzles being solved in only 2-3 moves.
    return {"Easy": 12, "Medium": 20, "Hard": 28}[level]


def get_minimum_conflicts(level):
    return {"Easy": 6, "Medium": 10, "Hard": 14}[level]

# 2. GENERATE A VALID SUDOKU SOLUTION
# ============================================================
def generate_sudoku(rng=None):
    """
    Returns a valid, randomised 9x9 Sudoku solution.

    Starts from the classic pattern and then applies validity-preserving
    shuffles (digit relabelling, row/column swaps inside bands/stacks,
    and band/stack shuffles), so every game gets a different board.
    """
    rng = rng or random

    base = [
        [(r * 3 + r // 3 + c) % 9 + 1 for c in range(9)]
        for r in range(9)
    ]

    digits = list(range(1, 10))
    rng.shuffle(digits)

    def shuffled_axis():
        groups = [0, 1, 2]
        rng.shuffle(groups)
        order = []
        for g in groups:
            inner = [0, 1, 2]
            rng.shuffle(inner)
            order.extend(g * 3 + k for k in inner)
        return order

    row_order = shuffled_axis()
    col_order = shuffled_axis()

    return [
        [digits[base[r][c] - 1] for c in col_order]
        for r in row_order
    ]
def flatten_board(board):
    return tuple(value for row in board for value in row)

# 3. COUNT SUDOKU CONFLICTS
# ============================================================
ROW_UNITS = [[r * 9 + c for c in range(9)] for r in range(9)]
COL_UNITS = [[r * 9 + c for r in range(9)] for c in range(9)]
BOX_UNITS = [
    [r * 9 + c for r in range(br, br + 3) for c in range(bc, bc + 3)]
    for br in range(0, 9, 3)
    for bc in range(0, 9, 3)
]
ALL_UNITS = ROW_UNITS + COL_UNITS + BOX_UNITS

def _unit_conflicts(state, unit):
    """Number of duplicate pairs inside one row / column / box."""
    counts = Counter(state[i] for i in unit)
    return sum(n * (n - 1) // 2 for n in counts.values())


def count_conflicts(state):
    """Total duplicate pairs over all rows, columns and boxes."""
    return sum(_unit_conflicts(state, unit) for unit in ALL_UNITS)

def _swap_delta(old_state, new_state, i, j):
    """
    Change in conflict count caused by swapping adjacent tiles i < j.

    Swaps happen inside one 3x3 box, so a horizontal swap only changes the
    two columns involved and a vertical swap only changes the two rows.
    """
    if j - i == 1:
        units = (COL_UNITS[i % 9], COL_UNITS[j % 9])
    else:
        units = (ROW_UNITS[i // 9], ROW_UNITS[j // 9])

    before = sum(_unit_conflicts(old_state, u) for u in units)
    after = sum(_unit_conflicts(new_state, u) for u in units)
    return after - before

# 4. A* SOLVER
# f(n) = g(n) + W * h(n)
# g(n) = weighted swap cost (sum of the two tile values)
# h(n) = row + column + box conflicts
# ============================================================

# Progressively greedier weights: the first one gives the shortest paths,
# the later ones guarantee an answer quickly on harder boards.
HEURISTIC_WEIGHTS = (10, 20, 40)
HEURISTIC_WEIGHT = HEURISTIC_WEIGHTS[0]


def astar_solve(start,legal_pairs,max_expansions=30000,max_seconds=3.0,weight=HEURISTIC_WEIGHT,):
    """
    Returns (path, explored).
    """
    start_h = count_conflicts(start)

    if start_h == 0:
        return [], 0

    frontier = []
    counter = itertools.count()
    g_score = {start: 0}
    parent = {}

    heapq.heappush(
        frontier,
        (weight * start_h, 0, next(counter), start, start_h)
    )

    explored = 0
    deadline = time.monotonic() + max_seconds

    while frontier and explored < max_expansions:

        _, g, _, current, h = heapq.heappop(frontier)

        if g != g_score.get(current):
            continue

        explored += 1

        if h == 0:
            path = []
            state = current

            while state in parent:
                previous, move = parent[state]
                path.append(move)
                state = previous

            path.reverse()
            return path, explored

        if explored % 200 == 0 and time.monotonic() > deadline:
            break

        for i, j in legal_pairs:

            if current[i] == current[j]:
                continue

            next_state = list(current)
            next_state[i], next_state[j] = next_state[j], next_state[i]
            next_state = tuple(next_state)

            new_g = g + current[i] + current[j]

            if new_g < g_score.get(next_state, float("inf")):
                g_score[next_state] = new_g
                parent[next_state] = (current, (i, j))

                new_h = h + _swap_delta(current, next_state, i, j)

                heapq.heappush(
                    frontier,
                    (
                        new_g + weight * new_h,
                        new_g,
                        next(counter),
                        next_state,
                        new_h,
                    )
                )

    return None, explored


def solve_puzzle(start, legal_pairs, seconds_per_try=1.0):
    """
    Runs A* with progressively greedier heuristic weights until a
    solution is found.  Returns (path, explored); path is None on failure.
    """
    total_explored = 0

    for weight in HEURISTIC_WEIGHTS:
        path, explored = astar_solve(
            start,
            legal_pairs,
            max_expansions=30000,
            max_seconds=seconds_per_try,
            weight=weight,
        )
        total_explored += explored

        if path is not None:
            return path, total_explored

    return None, total_explored


# ============================================================
# 5. MESA CELL AGENT
# Works with Mesa 2.x and Mesa 3.x
# ============================================================

class GridCellAgent(mesa.Agent):

    def __init__(self, model, row, col, value, fixed=False):

        try:
            # Mesa 3.x: Agent(model)  (unique_id is assigned automatically)
            super().__init__(model)
        except TypeError:
            # Mesa 2.x: Agent(unique_id, model)
            super().__init__(row * 9 + col, model)

        self.row = row
        self.col = col
        self.value = value
        self.fixed = fixed

    @property
    def index(self):
        return self.row * 9 + self.col

    def is_valid(self):
        return self.model.is_cell_valid(self.row, self.col)


# ============================================================
# 6. MESA MODEL
# ============================================================

class SudambleModel(mesa.Model):

    def __init__(self, level="Easy", seed=None):
        super().__init__()

        if level not in LEVELS:
            raise ValueError(f"level must be one of {LEVELS}")

        # Mesa exposes `self.random`; fall back to a private RNG if needed.
        self._rng = getattr(self, "random", None) or random.Random()
        if seed is not None:
            self._rng.seed(seed)

        self.level = level
        self.fixed_count = get_fixed_count(level)
        self.solution = flatten_board(generate_sudoku(self._rng))

        self.path_cost = 0
        self.manual_steps = 0
        self.ai_steps = 0
        self.states_explored = 0

        self.completed = False
        self.completed_by_ai = False
        self.rating_shown = False
        self.stars = None
        self.rating_text = ""

        self.move_history = []
        self.scramble_history = []

        # --- fixed tiles + legal adjacent pairs --------------------
        # Swaps stay within the same 3x3 box.
        self.fixed_indices, self.legal_pairs = self._choose_fixed_and_pairs()
        self.legal_pair_set = {
            tuple(sorted(pair)) for pair in self.legal_pairs
        }

        # --- one Mesa agent per cell -------------------------------
        self.cells = []

        for r in range(9):
            for c in range(9):
                i = r * 9 + c
                self.cells.append(
                    GridCellAgent(
                        self, r, c, self.solution[i],
                        fixed=(i in self.fixed_indices)
                    )
                )

        # --- scramble movable tiles only ---------------------------
        self._scramble()

        self.initial_state = self.state()
        self.move_history = []
        self.path_cost = 0

        # --- pure A* reference for this exact initial puzzle -------
        path, self.reference_explored = solve_puzzle(
            self.initial_state,
            self.legal_pairs,
        )

        if path is not None:
            self.reference_source = "A*"
        else:
            # A* hit its search limit: use the (reduced) reverse of the
            # scramble as the benchmark so a rating is still available.
            path = self._recovery_path()
            self.reference_source = "scramble reversal"

        self.ai_reference_path = path
        self.ai_reference_steps = len(path)

    # --------------------------------------------------------
    # Puzzle construction helpers
    # --------------------------------------------------------

    def _choose_fixed_and_pairs(self):

        for attempt in itertools.count():

            fixed_indices = set(
                self._rng.sample(range(81), self.fixed_count)
            )

            legal_pairs = []

            for r in range(9):
                for c in range(9):

                    i = r * 9 + c

                    if c < 8 and c // 3 == (c + 1) // 3:
                        j = i + 1
                        if i not in fixed_indices and j not in fixed_indices:
                            legal_pairs.append((i, j))

                    if r < 8 and r // 3 == (r + 1) // 3:
                        j = i + 9
                        if i not in fixed_indices and j not in fixed_indices:
                            legal_pairs.append((i, j))

            # Prefer boards with a reasonable number of legal swaps.
            needed = 6 if attempt < 500 else 1

            if len(legal_pairs) >= needed:
                return fixed_indices, legal_pairs

    def _scramble(self):
        """
        Random walk over legal swaps, never immediately undoing the
        previous swap, and requiring a meaningful number of conflicts.
        """
        minimum_conflicts = get_minimum_conflicts(self.level)
        base_moves = get_scramble_moves(self.level)

        for attempt in range(200):

            for i, agent in enumerate(self.cells):
                agent.value = self.solution[i]

            self.scramble_history = []
            previous_pair = None
            number_of_moves = base_moves + (attempt // 40) * 4

            for _ in range(number_of_moves):
                choices = [
                    pair for pair in self.legal_pairs
                    if tuple(sorted(pair)) != previous_pair
                ]
                if not choices:
                    choices = self.legal_pairs

                i, j = self._rng.choice(choices)
                self._swap_values(i, j)
                self.scramble_history.append((i, j))
                previous_pair = tuple(sorted((i, j)))

            if count_conflicts(self.state()) >= minimum_conflicts:
                return

        # Safety net: never hand the player an already-solved board.
        while count_conflicts(self.state()) == 0:
            i, j = self._rng.choice(self.legal_pairs)
            self._swap_values(i, j)
            self.scramble_history.append((i, j))

    # --------------------------------------------------------
    # State helpers
    # --------------------------------------------------------

    def state(self):
        return tuple(agent.value for agent in self.cells)

    @property
    def conflicts(self):
        return count_conflicts(self.state())

    def _swap_values(self, i, j):
        self.cells[i].value, self.cells[j].value = (
            self.cells[j].value,
            self.cells[i].value
        )

    def is_cell_valid(self, row, col):

        state = self.state()
        value = state[row * 9 + col]

        row_values = [state[row * 9 + c] for c in range(9)]
        col_values = [state[r * 9 + col] for r in range(9)]

        br = (row // 3) * 3
        bc = (col // 3) * 3

        box_values = [
            state[r * 9 + c]
            for r in range(br, br + 3)
            for c in range(bc, bc + 3)
        ]

        return (
            row_values.count(value) == 1
            and col_values.count(value) == 1
            and box_values.count(value) == 1
        )

    def neighbours_of(self, index):
        """Indices that `index` may legally be swapped with."""
        result = []
        for a, b in self.legal_pairs:
            if a == index:
                result.append(b)
            elif b == index:
                result.append(a)
        return result

    # --------------------------------------------------------
    # Moves
    # --------------------------------------------------------

    def swap_indices(self, i, j, source="manual"):
        """Safely swap one legal adjacent pair and return True on success."""

        # Normalize the pair before validation so (i, j) and (j, i)
        # behave identically.
        try:
            i = int(i)
            j = int(j)
        except (TypeError, ValueError):
            return False

        if not (0 <= i < len(self.cells) and 0 <= j < len(self.cells)):
            return False

        if i == j or self.completed:
            return False

        pair = tuple(sorted((i, j)))

        # This is the single source of truth for legal player/AI swaps.
        if pair not in self.legal_pair_set:
            return False

        if self.cells[i].fixed or self.cells[j].fixed:
            return False

        value_a = self.cells[i].value
        value_b = self.cells[j].value

        # Do the actual value exchange atomically.
        self.cells[i].value = value_b
        self.cells[j].value = value_a
        self.move_history.append((i, j))

        if source == "manual":
            self.manual_steps += 1
            self.path_cost += value_a + value_b
        elif source == "ai":
            self.ai_steps += 1
            self.path_cost += value_a + value_b

        return True

    # --------------------------------------------------------
    # AI helpers
    # --------------------------------------------------------

    def _recovery_path(self):
        """
        Legal swaps that undo every move made so far (and the scramble),
        with immediate back-and-forth pairs cancelled.  This is NOT an A*
        solution; it is only a guaranteed fallback.
        """
        reduced = []

        for pair in (
            list(reversed(self.move_history))
            + list(reversed(self.scramble_history))
        ):
            if reduced and tuple(sorted(reduced[-1])) == tuple(sorted(pair)):
                reduced.pop()
            else:
                reduced.append(pair)

        return reduced

    def plan_ai_solution(self):
        """
        Returns (path, method) for the CURRENT board.
        method is "A*" or "recovery".  Does not change the board.
        """
        path, explored = solve_puzzle(self.state(), self.legal_pairs)
        self.states_explored = explored

        if path is not None:
            return path, "A*"

        return self._recovery_path(), "recovery"

    # --------------------------------------------------------
    # PLAYER RATING: COMPARE MANUAL STEPS WITH A* STEPS
    # --------------------------------------------------------

    def calculate_rating(self):

        if self.ai_reference_steps is None:
            self.rating_text = (
                "Rating unavailable: no reference solution was found."
            )
            return None

        player_steps = self.manual_steps
        ai_steps = self.ai_reference_steps

        if ai_steps == 0:
            ratio = 1.0 if player_steps == 0 else float("inf")
        else:
            ratio = player_steps / ai_steps

        if ratio <= 1.0:
            stars = 5
        elif ratio <= 1.25:
            stars = 4
        elif ratio <= 1.50:
            stars = 3
        elif ratio <= 2.0:
            stars = 2
        else:
            stars = 1

        self.stars = stars
        self.rating_text = (
            f"Your manual moves: {player_steps} | "
            f"Pure {self.reference_source} moves: {ai_steps}"
        )

        return stars

    def check_completion(self, by_ai=False):

        if self.conflicts != 0:
            return False

        self.completed = True
        self.completed_by_ai = by_ai

        if not self.rating_shown:
            self.rating_shown = True

            if not by_ai:
                self.calculate_rating()

        return True
