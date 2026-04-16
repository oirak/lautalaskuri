import re
import streamlit as st

st.set_page_config(page_title="Lautalaskuri", layout="wide")
st.title("Lautalaskuri")
st.write("Syötä tarvittavat pätkät, ostolautojen pituudet ja sahaushukka.")

# --------------------------------------------------
# APUTOIMINNOT
# --------------------------------------------------

def cm_text_to_mm(text: str, field_name: str) -> int:
    try:
        value_cm = float(text.replace(",", ".").strip())
    except Exception:
        raise ValueError(f"Kenttä '{field_name}' ei ole kelvollinen numero.")

    if value_cm <= 0:
        raise ValueError(f"Kentän '{field_name}' täytyy olla yli 0.")

    return round(value_cm * 10)


def mm_to_cm(mm: int) -> str:
    return f"{mm / 10:.1f} cm"


def mm_to_m(mm: int) -> str:
    return f"{mm / 1000:.2f} m"


def parse_store_lengths(text: str) -> list[int]:
    raw_parts = re.split(r"[,\n;]+", text.strip())
    result = []

    for i, part in enumerate(raw_parts, start=1):
        part = part.strip()
        if not part:
            continue
        result.append(cm_text_to_mm(part, f"kaupan lautapituus {i}"))

    if not result:
        raise ValueError("Anna vähintään yksi kaupan lautapituus.")

    return sorted(result)


def parse_cutlist(text: str) -> list[int]:
    pieces = []
    rows = text.strip().splitlines()

    if not rows:
        raise ValueError("Leikkauslista on tyhjä.")

    for row_num, row in enumerate(rows, start=1):
        row = row.strip()
        if not row:
            continue

        parts = [p.strip() for p in re.split(r"[;,]", row)]
        if len(parts) != 2:
            raise ValueError(
                f"Leikkauslistan rivi {row_num} pitää olla muodossa: pituus, määrä"
            )

        length_mm = cm_text_to_mm(parts[0], f"leikkauslista rivi {row_num} pituus")

        try:
            qty = int(parts[1])
        except Exception:
            raise ValueError(
                f"Leikkauslistan rivin {row_num} määrä ei ole kelvollinen kokonaisluku."
            )

        if qty <= 0:
            raise ValueError(
                f"Leikkauslistan rivin {row_num} määrän täytyy olla yli 0."
            )

        for _ in range(qty):
            pieces.append(length_mm)

    if not pieces:
        raise ValueError("Leikkauslista on tyhjä.")

    return pieces


def used_length_mm(pieces_mm: list[int], kerf_mm: int) -> int:
    if not pieces_mm:
        return 0
    return sum(pieces_mm) + max(0, len(pieces_mm) - 1) * kerf_mm


def choose_best_board(remaining_pieces_mm: list[int], stock_lengths_mm: list[int], kerf_mm: int):
    best_choice = None

    for stock_mm in stock_lengths_mm:
        candidate_indices = []
        weights = []

        for i, piece_mm in enumerate(remaining_pieces_mm):
            if piece_mm <= stock_mm:
                candidate_indices.append(i)
                weights.append(piece_mm + kerf_mm)

        if not candidate_indices:
            continue

        capacity = stock_mm + kerf_mm

        dp = [-1] * (capacity + 1)
        prev = [None] * (capacity + 1)
        dp[0] = 0

        for local_idx, weight in enumerate(weights):
            for c in range(capacity, weight - 1, -1):
                if dp[c - weight] != -1:
                    new_val = dp[c - weight] + weight
                    if new_val > dp[c]:
                        dp[c] = new_val
                        prev[c] = (c - weight, local_idx)

        best_c = max(range(capacity + 1), key=lambda c: dp[c])

        if dp[best_c] <= 0:
            continue

        chosen_local = []
        c = best_c
        while c != 0 and prev[c] is not None:
            prev_c, local_idx = prev[c]
            chosen_local.append(local_idx)
            c = prev_c

        chosen_local.reverse()

        chosen_global_indices = [candidate_indices[i] for i in chosen_local]
        chosen_pieces = [remaining_pieces_mm[i] for i in chosen_global_indices]
        used_mm = used_length_mm(chosen_pieces, kerf_mm)
        waste_mm = stock_mm - used_mm

        if waste_mm < 0:
            continue

        choice = {
            "stock_mm": stock_mm,
            "indices": chosen_global_indices,
            "pieces_mm": chosen_pieces,
            "used_mm": used_mm,
            "waste_mm": waste_mm,
        }

        if best_choice is None:
            best_choice = choice
        else:
            if (
                choice["waste_mm"] < best_choice["waste_mm"]
                or (
                    choice["waste_mm"] == best_choice["waste_mm"]
                    and choice["stock_mm"] < best_choice["stock_mm"]
                )
                or (
                    choice["waste_mm"] == best_choice["waste_mm"]
                    and choice["stock_mm"] == best_choice["stock_mm"]
                    and len(choice["pieces_mm"]) > len(best_choice["pieces_mm"])
                )
            ):
                best_choice = choice

    return best_choice


def optimize_cutting(pieces_mm: list[int], stock_lengths_mm: list[int], kerf_mm: int):
    if not pieces_mm:
        return []

    max_stock = max(stock_lengths_mm)
    too_long = [p for p in pieces_mm if p > max_stock]
    if too_long:
        longest = max(too_long)
        raise ValueError(
            f"Tarvittava pätkä {mm_to_cm(longest)} ei mahdu yhteenkään ostolautaan. "
            f"Pisin ostolauta on {mm_to_cm(max_stock)}."
        )

    remaining = sorted(pieces_mm, reverse=True)
    boards = []

    while remaining:
        choice = choose_best_board(remaining, stock_lengths_mm, kerf_mm)

        if choice is None or not choice["pieces_mm"]:
            raise ValueError("Leikkausoptimointi epäonnistui. Tarkista syötteet.")

        board = {
            "stock_mm": choice["stock_mm"],
            "pieces_mm": sorted(choice["pieces_mm"], reverse=True),
            "used_mm": choice["used_mm"],
            "waste_mm": choice["waste_mm"],
        }
        boards.append(board)

        remove_set = set(choice["indices"])
        remaining = [p for idx, p in enumerate(remaining) if idx not in remove_set]

    return boards


def group_boards(boards: list[dict], kerf_mm: int) -> list[dict]:
    grouped = {}

    for board in boards:
        key = (
            board["stock_mm"],
            tuple(board["pieces_mm"]),
            board["used_mm"],
            board["waste_mm"],
            max(0, len(board["pieces_mm"]) - 1) * kerf_mm,
        )

        if key not in grouped:
            grouped[key] = {
                "count": 0,
                "stock_mm": board["stock_mm"],
                "pieces_mm": board["pieces_mm"],
                "used_mm": board["used_mm"],
                "waste_mm": board["waste_mm"],
                "cuts_count": max(0, len(board["pieces_mm"]) - 1),
                "cuts_mm": max(0, len(board["pieces_mm"]) - 1) * kerf_mm,
            }

        grouped[key]["count"] += 1

    result = list(grouped.values())

    result.sort(
        key=lambda x: (
            x["stock_mm"],
            tuple(-p for p in x["pieces_mm"]),
            x["waste_mm"],
        )
    )

    return result


# --------------------------------------------------
# KÄYTTÖLIITTYMÄ
# --------------------------------------------------

col1, col2 = st.columns(2)

with col1:
    store_lengths_text = st.text_area(
        "Kaupan lautapituudet cm (yksi tai useita, pilkulla eroteltuna)",
        value="300"
    )
    kerf_text = st.text_input("Sahaushukka per katkaisu cm", value="1")

with col2:
    cutlist_text = st.text_area(
        "Leikkauslista (pituus, määrä)",
        value="200, 10\n305, 30\n244, 8",
        height=220
    )

st.caption("Esimerkki: 200, 10 = tarvitaan 10 kappaletta 200 cm pätkiä.")

if st.button("Laske"):
    try:
        stock_lengths_mm = parse_store_lengths(store_lengths_text)
        kerf_mm = cm_text_to_mm(kerf_text, "Sahaushukka per katkaisu cm")
        pieces_mm = parse_cutlist(cutlist_text)

        boards = optimize_cutting(
            pieces_mm=pieces_mm,
            stock_lengths_mm=stock_lengths_mm,
            kerf_mm=kerf_mm
        )

        grouped_boards = group_boards(boards, kerf_mm)

        total_piece_mm = sum(pieces_mm)
        total_stock_mm = sum(board["stock_mm"] for board in boards)
        total_used_mm = sum(board["used_mm"] for board in boards)
        total_waste_mm = sum(board["waste_mm"] for board in boards)

        if total_waste_mm < 0:
            raise ValueError("Laskenta tuotti negatiivisen hukan, mikä ei ole sallittua.")

        st.subheader("Yhteenveto")
        st.write(f"Tarvittavia pätkiä: **{len(pieces_mm)} kpl**")
        st.write(f"Pätkien yhteispituus: **{mm_to_m(total_piece_mm)}**")
        st.write(f"Ostolautoja tarvitaan: **{len(boards)} kpl**")
        st.write(f"Ostettava kokonaismäärä: **{mm_to_m(total_stock_mm)}**")
        st.write(f"Käytetty pituus sahaushukat mukana: **{mm_to_m(total_used_mm)}**")
        st.write(f"Hukka yhteensä: **{mm_to_m(total_waste_mm)}**")

        if total_stock_mm > 0:
            waste_pct = 100 * total_waste_mm / total_stock_mm
            st.write(f"Hukka prosentteina: **{waste_pct:.2f} %**")

        st.subheader("Ostolautojen jakauma")
        counts = {}
        for board in boards:
            counts[board["stock_mm"]] = counts.get(board["stock_mm"], 0) + 1

        for stock_mm in sorted(counts.keys()):
            st.write(f"- {counts[stock_mm]} kpl × {mm_to_cm(stock_mm)}")

        st.subheader("Leikkaussuunnitelma")
        for group in grouped_boards:
            pieces_text = ", ".join(mm_to_cm(x) for x in group["pieces_mm"])

            st.markdown(f"**{group['count']} kpl samalla leikkauskuviolla**")
            st.write(f"Ostolauta: {mm_to_cm(group['stock_mm'])} ({mm_to_m(group['stock_mm'])})")
            st.write(f"Pätkät: {pieces_text}")
            st.write(f"Sahauksia / lauta: {group['cuts_count']} kpl")
            st.write(f"Sahaushukka / lauta: {mm_to_cm(group['cuts_mm'])}")
            st.write(f"Käytetty / lauta: {mm_to_cm(group['used_mm'])} ({mm_to_m(group['used_mm'])})")
            st.write(f"Hukka / lauta: {mm_to_cm(group['waste_mm'])} ({mm_to_m(group['waste_mm'])})")
            st.write("---")

    except Exception as e:
        st.error(str(e))