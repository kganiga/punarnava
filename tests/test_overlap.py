from punarnava.overlap import clean


def block(y0, y1, text, x0=0, x1=600, type_="Text"):
    return {"type": type_, "bbox_xyxy": [x0, y0, x1, y1], "text": text}


def test_lines_read_by_both_overlapping_paragraphs_are_removed():
    a = block(40, 320, "the first paragraph opens here\nand it ends with this line.\nthe second paragr")
    b = block(250, 440, "ends with this line.\nthe second paragraph begins\nand carries on")
    assert clean([a, b]) == 2
    assert a["text"] == "the first paragraph opens here\nand it ends with this line."
    assert b["text"] == "the second paragraph begins\nand carries on"


def test_a_real_last_line_is_kept_when_the_next_block_repeats_only_its_end():
    a = block(40, 320, "some opening words here\nthen he said it and finished speaking.")
    b = block(250, 440, "finished speaking.\nthe crowd cheered loudly")
    clean([a, b])
    assert a["text"].endswith("then he said it and finished speaking.")
    assert b["text"] == "the crowd cheered loudly"


def test_blocks_that_do_not_overlap_are_left_alone():
    a = block(40, 200, "a paragraph that ends\nwith the same words")
    b = block(210, 400, "with the same words\nas the next one starts")
    assert clean([a, b]) == 0


def test_other_column_and_non_text_blocks_are_ignored():
    a = block(40, 320, "left column text line\nnext paragraph start", x1=600)
    b = block(250, 440, "next paragraph start here\nmore", x0=650, x1=1250)
    title = block(250, 440, "next paragraph start here", type_="Title")
    assert clean([a, b, title]) == 0


def test_a_line_read_twice_in_a_row_is_kept_once():
    a = block(40, 320, "a long line that was read twice\na long line that was read twice\nend")
    clean([a])
    assert a["text"] == "a long line that was read twice\nend"
