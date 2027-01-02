"""The next stretch of a way with enemies about: around all of them, not straight at where it leads."""
import heapq

REACH = 24  # steps looked ahead; further off they will stand elsewhere by then


def octile(ax, ay, bx, by):
    a, b = sorted((abs(ax - bx), abs(ay - by)))
    return b + .41 * a


def fear(gap):
    """What a step costs beyond itself that ends with an enemy @p gap tiles away."""
    return 0 if gap >= 7 else 40 if gap <= 1 else (7 - gap) ** 2 / 3


def nearest_on(foes, x, y, n):
    """How near any of @p foes [(dx, dy, pace)] may be at that offset in @p n steps. Half of their way counts: some have not
    noticed us, and those behind us must not weigh more than the one ahead. And no more than four of it: where they are by
    then nobody knows, and counted on and on they would be everywhere."""
    return min((max(abs(x - a), abs(y - b)) - min(4, .5 * pace * n) for a, b, pace in foes), default=99)


def stretch(tiles, foes, goal, speed=1, steps=10):
    """@p tiles {(dx, dy): what it costs to stand there, 0 for open ground}, @p foes [(dx, dy, pace)], @p goal (dx, dy), all from
    where we stand. They come closer while we walk: each is counted from where it can be by then, if it has noticed us.
    @return (the way, a list of tiles up to @p steps long; the nearest that any of them gets on it), or ([], 0)."""
    def gap(x, y, n):
        return nearest_on(foes, x, y, n / speed)
    best, came, todo = {(0, 0): 0}, {(0, 0): (None, 0)}, [(0, 0, 0, 0)]
    ends = []
    while todo:
        cost, n, x, y = heapq.heappop(todo)
        if cost > best[x, y]:
            continue
        left = octile(x, y, *goal)
        if n:
            # to stop short of them is no way past them: what lies ahead of a near end is not paid for yet
            ends.append((cost + left + (3 * max(0, 12 - n) if left else 0), -n, x, y))
        if n >= REACH:
            continue
        for dx in (-1, 0, 1):
            for dy in (-1, 0, 1):
                at = x + dx, y + dy
                if at == (x, y) or at not in tiles:
                    continue
                c = cost + (1.41 if dx and dy else 1) + tiles[at] + fear(gap(*at, n + 1))
                if c < best.get(at, 1e9):
                    best[at], came[at] = c, ((x, y), n + 1)
                    heapq.heappush(todo, (c, n + 1, *at))
    if not ends:
        return [], 0
    at, way = min(ends)[2:], []
    while at != (0, 0):
        way.append(at)
        at = came[at][0]
    way = way[::-1][:steps]
    return way, min(gap(*at, n + 1) for n, at in enumerate(way))


def legs(way, most=5):
    """Where to walk to one after the other, so that the shortest way to each is the one that was meant."""
    marks, i = [], -1
    while i < len(way) - 1:
        i = min(i + most, len(way) - 1)
        marks.append(way[i])
    return marks
