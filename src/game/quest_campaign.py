"""Bundled v63000 exploration course. Project placement on the supplied first map."""

from game import server_clock


def _object(uid, kind, x, y, name="", values=(0, 0, 0, 0, 0), icon=0):
    return dict(uid=uid, type=kind, map_id=1, pos_id_x=x, pos_id_y=y, name=name, icon_id=icon,
                **{f"param{i}": value for i, value in enumerate(values, 1)})


def course(grid):
    # Retain distinct base tile families, using only chips present on the original prefab.
    chips = {base + offset: image for image, base in enumerate((50, 80, 110, 140), 1)
             for offset in range(11)}
    chips[200] = 1
    masses = []
    for code in grid.image_numbers:
        image = chips.get(code, code)
        masses.append(dict(mass_type=code, image_no=image, move_flag=0, damage_value=0,
                           ene_encount_rate=10 if code == 112 else 0, ene_encount_table_id=int(code == 112)))
    objects = [
        _object(1, 40, 64, 64), _object(2, 13, 65, 64, "銅の鍵", (1, 0, 0, 0, 0)),
        _object(3, 8, 66, 64), _object(4, 19, 67, 64, "両", (20, 0, 0, 0, 0), 4),
        _object(5, 29, 64, 63, "熱血足軽", (21, 1, 100, 100, 0)),
        _object(6, 1, 63, 64, "両", (0, 0, 20, 0, 0), 4), _object(7, 41, 64, 65, values=(1, 0, 0, 0, 0)),
    ]
    points = {1: 1, 2: 5, 5: 2, 7: 2, 8: 10, 9: 20, 10: 2, 11: 2}
    player = dict(pos_id_x=64, pos_id_y=64, hp_rate=1.0, remaining_step_num=5, search_point=0,
                  movable_flag_array=[], damage_reduce_rate_array=[0, 0], key_num_array=[0]*5,
                  encount_adjust_rate=0, auto_recover_rate=0)
    param = dict(quest_id=1, map_id=1, start_pos_id_x=64, start_pos_id_y=64,
                 end_time=server_clock.week_end(), is_outside_period=False, quest_player=player,
                 quest_map_obj=objects, quest_map_mass=masses,
                 quest_search_point=[dict(search_point_id=i, get_point=points.get(i, 1)) for i in range(1, 17)])
    return dict(quest=param, boards={"1": "東には銅の鍵と扉、北には熱血足軽。探索ポイント10ごとに20両。"},
                encounters={1: 21}, symbols={29: 21}, charge=5, milestone=10, money=20)
