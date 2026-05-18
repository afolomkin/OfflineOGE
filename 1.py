import flet as ft
import flet.canvas as cv
import time


def main(page: ft.Page):
    page.title = "Paint"

    canvas = cv.Canvas(expand=True)
    paint_draw = ft.Paint(color="#FF0000", style=ft.PaintingStyle.FILL)

    DRAW_R = 3
    ERASE_R = 15
    UPDATE_INTERVAL = 1 / 30

    draw_buffer = []
    needs_update = False
    last_update = 0.0

    def flush():
        nonlocal needs_update, last_update, draw_buffer

        if draw_buffer:
            for x, y in draw_buffer:
                canvas.shapes.append(
                    cv.Circle(x=x, y=y, radius=DRAW_R, paint=paint_draw)
                )
            draw_buffer.clear()
            needs_update = True

        now = time.perf_counter()
        if needs_update and now - last_update >= UPDATE_INTERVAL:
            canvas.update()
            last_update = now
            needs_update = False

    def on_draw(e):
        draw_buffer.append((e.local_position.x, e.local_position.y))
        flush()

    def on_erase(e):
        nonlocal needs_update
        x, y = e.local_position.x, e.local_position.y
        r2 = ERASE_R * ERASE_R
        to_remove = []
        for i, shape in enumerate(canvas.shapes):
            if isinstance(shape, cv.Circle):
                dx = shape.x - x
                dy = shape.y - y
                if dx * dx + dy * dy <= r2:
                    to_remove.append(i)
        if to_remove:
            for i in reversed(to_remove):
                canvas.shapes.pop(i)
            needs_update = True
        flush()

    page.add(
        ft.Container(
            content=ft.GestureDetector(
                content=canvas,
                on_pan_start=on_draw,
                on_pan_update=on_draw,
                on_right_pan_start=on_erase,
                on_right_pan_update=on_erase,
            ),
            bgcolor=ft.Colors.WHITE,
            expand=True,
        )
    )


if __name__ == "__main__":
    ft.run(main)
