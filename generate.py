import csv
import os
import re
import math
import sys
import traceback
import drawsvg as draw
from typing import Optional, Dict, Any, Tuple

OUT_DIR = "output"

# ---------------- Error handling helpers ----------------

class BearingGeneratorError(Exception):
    """Base exception for bearing generator errors"""
    pass

class CSVValidationError(BearingGeneratorError):
    """Raised when CSV data is invalid"""
    pass

class DrawingError(BearingGeneratorError):
    """Raised when SVG drawing fails"""
    pass

def log_error(message: str, error: Exception = None):
    """Log error messages consistently"""
    print(f"❌ ERROR: {message}", file=sys.stderr)
    if error:
        print(f"   Details: {str(error)}", file=sys.stderr)

def log_warning(message: str):
    """Log warning messages"""
    print(f"⚠️  WARNING: {message}")

def log_success(message: str):
    """Log success messages"""
    print(f"✓ {message}")

# ---------------- CSV helpers ----------------

def to_mm(value) -> float:
    """Convert a value to millimeters, handling various formats"""
    try:
        if value is None:
            raise ValueError("Value is None")
        
        s = str(value).strip()
        if s == "":
            raise ValueError("Empty numeric value")
        
        # Remove 'mm' suffix if present
        s2 = s.lower()
        s2 = re.sub(r"\s*mm\s*$", "", s2).strip()
        
        result = float(s2)
        
        # Validate reasonable range for bearing dimensions
        if result <= 0:
            raise ValueError(f"Dimension must be positive, got {result}")
        if result > 10000:  # 10 meters seems unreasonable for a bearing
            log_warning(f"Unusually large dimension: {result}mm")
        
        return result
        
    except ValueError as e:
        raise CSVValidationError(f"Invalid numeric value '{value}': {e}")

def norm_key(k: str) -> str:
    """
    Normalize headers and avoid D1/d1 collision:
      - 'd1' -> 'd1_inner'
      - 'D1' -> 'd1_outer'
    """
    if k is None:
        return ""
    raw = k.strip().lstrip("\ufeff")
    if raw == "d1":
        return "d1_inner"
    if raw == "D1":
        return "d1_outer"
    return raw.lower().replace(" ", "_")

def get_float(row: Dict[str, Any], key: str, default: Optional[float] = None) -> Optional[float]:
    """Safely extract a float value from a row"""
    try:
        v = row.get(key, "")
        if v is None or str(v).strip() == "":
            return default
        return to_mm(v)
    except Exception as e:
        log_warning(f"Could not parse '{key}': {e}")
        return default

def fmt_mm(x: float) -> str:
    """Format millimeter value (5.0 -> 5, 6.5 -> 6.5)"""
    try:
        return f"{x:g}"
    except Exception:
        return str(x)

def validate_bearing_dimensions(d_mm: float, D_mm: float, B_mm: float, part: str) -> Tuple[bool, Optional[str]]:
    """
    Validate that bearing dimensions make physical sense
    Returns: (is_valid, error_message)
    """
    try:
        # Check that outer diameter > inner diameter
        if D_mm <= d_mm:
            return False, f"Outer diameter (D={D_mm}mm) must be greater than inner diameter (d={d_mm}mm)"
        
        # Check minimum clearance
        if D_mm - d_mm < 1:
            return False, f"Insufficient clearance between inner and outer diameters: {D_mm - d_mm}mm"
        
        # Check reasonable width
        if B_mm < 0.5:
            return False, f"Width (B={B_mm}mm) is too small"
        
        # Check aspect ratio warnings
        if B_mm > D_mm * 2:
            log_warning(f"Part {part}: Width is unusually large compared to diameter (B/D ratio: {B_mm/D_mm:.2f})")
        
        return True, None
        
    except Exception as e:
        return False, f"Validation error: {e}"


# ---------------- Drawing helpers ----------------

def add_panel(d: draw.Drawing, cx: float, cy: float, w: float, h: float, fill: str = "#e9e9e9"):
    """Add background panel"""
    try:
        d.append(draw.Rectangle(cx - w / 2, cy - h / 2, w, h, fill=fill, stroke="none"))
    except Exception as e:
        raise DrawingError(f"Failed to add panel: {e}")

def add_centerline(d: draw.Drawing, x1: float, y1: float, x2: float, y2: float):
    """Add dashed centerline"""
    try:
        d.append(draw.Line(x1, y1, x2, y2, stroke="#000", stroke_width=1, stroke_dasharray="6,6"))
    except Exception as e:
        raise DrawingError(f"Failed to add centerline: {e}")

def arrow(d: draw.Drawing, x: float, y: float, angle: float, size: float = 8):
    """Draw dimension arrow"""
    try:
        tip = (x, y)
        back = (x - size * math.cos(angle), y - size * math.sin(angle))
        left = (back[0] + size * 0.6 * math.sin(angle), back[1] - size * 0.6 * math.cos(angle))
        right = (back[0] - size * 0.6 * math.sin(angle), back[1] + size * 0.6 * math.cos(angle))
        d.append(
            draw.Lines(
                tip[0], tip[1],
                left[0], left[1],
                right[0], right[1],
                close=True, fill="#000", stroke="none"
            )
        )
    except Exception as e:
        raise DrawingError(f"Failed to draw arrow: {e}")

def dim_v(d: draw.Drawing, x: float, y1: float, y2: float, label: str, 
          ext_from_x: Optional[float] = None, text_size: int = 18, side: str = "right"):
    """Draw vertical dimension"""
    try:
        if y2 < y1:
            y1, y2 = y2, y1

        if ext_from_x is not None:
            d.append(draw.Line(ext_from_x, y1, x, y1, stroke="#000", stroke_width=1))
            d.append(draw.Line(ext_from_x, y2, x, y2, stroke="#000", stroke_width=1))

        d.append(draw.Line(x, y1, x, y2, stroke="#000", stroke_width=1.6))
        arrow(d, x, y1, 3 * math.pi / 2)  # Arrow at top (y1) pointing down (inward)
        arrow(d, x, y2, math.pi / 2)      # Arrow at bottom (y2) pointing up (inward)

        # Position text outside the dimension line and rotate 90 degrees
        # For "left" side, text goes further left (negative); for "right" side, text goes further right (positive)
        offset = -15 if side == "right" else 15
        anchor = "middle"
        
        # Rotation direction: left side = -90 (bottom to top), right side = 90 (top to bottom)
        rotation = 90 if side == "left" else -90
        
        text_elem = draw.Text(
            label,
            text_size,
            x + offset,
            (y1 + y2) / 2,
            dominant_baseline="middle",
            text_anchor=anchor,
            fill="#000",
            font_weight="bold",
            transform=f"rotate({rotation}, {x + offset}, {(y1 + y2) / 2})"
        )
        d.append(text_elem)
    except Exception as e:
        raise DrawingError(f"Failed to draw vertical dimension: {e}")

def dim_h(d: draw.Drawing, y: float, x1: float, x2: float, label: str, 
          ext_from_y: Optional[float] = None, text_size: int = 18):
    """Draw horizontal dimension"""
    try:
        if x2 < x1:
            x1, x2 = x2, x1

        if ext_from_y is not None:
            d.append(draw.Line(x1, ext_from_y, x1, y, stroke="#000", stroke_width=1))
            d.append(draw.Line(x2, ext_from_y, x2, y, stroke="#000", stroke_width=1))

        d.append(draw.Line(x1, y, x2, y, stroke="#000", stroke_width=1.6))
        arrow(d, x1, y, math.pi)   # Arrow at left
        arrow(d, x2, y, 0.0)       # Arrow at right

        d.append(
            draw.Text(
                label,
                text_size,
                (x1 + x2) / 2,
                y - 8,
                text_anchor="middle",
                fill="#000",
                font_weight="bold",
            )
        )
    except Exception as e:
        raise DrawingError(f"Failed to draw horizontal dimension: {e}")


# ---------------- Hatching ----------------

def hatch_rect(d: draw.Drawing, x: float, y: float, w: float, h: float, 
               spacing: float = 10, angle_deg: float = 45, opacity: float = 0.45):
    """Draw hatch segments bounded inside the rectangle"""
    try:
        x0, x1 = x, x + w
        y0, y1 = y, y + h

        ang = math.radians(angle_deg)
        m = math.tan(ang)

        c_vals = [
            y0 - m * x0,
            y0 - m * x1,
            y1 - m * x0,
            y1 - m * x1,
        ]
        c_min, c_max = min(c_vals), max(c_vals)

        dc = spacing * math.sqrt(1 + m * m)

        group = draw.Group()
        c = c_min - 10 * dc

        while c <= c_max + 10 * dc:
            pts = []

            # x = x0
            yl = m * x0 + c
            if y0 <= yl <= y1:
                pts.append((x0, yl))

            # x = x1
            yr = m * x1 + c
            if y0 <= yr <= y1:
                pts.append((x1, yr))

            if abs(m) > 1e-9:
                # y = y0
                xt = (y0 - c) / m
                if x0 <= xt <= x1:
                    pts.append((xt, y0))

                # y = y1
                xb = (y1 - c) / m
                if x0 <= xb <= x1:
                    pts.append((xb, y1))
            else:
                if y0 <= c <= y1:
                    pts.append((x0, c))
                    pts.append((x1, c))

            if len(pts) >= 2:
                best = None
                best_d = -1
                for i in range(len(pts)):
                    for j in range(i + 1, len(pts)):
                        dx = pts[i][0] - pts[j][0]
                        dy = pts[i][1] - pts[j][1]
                        dd = dx * dx + dy * dy
                        if dd > best_d:
                            best_d = dd
                            best = (pts[i], pts[j])

                if best:
                    (p1, p2) = best
                    group.append(
                        draw.Line(
                            p1[0], p1[1], p2[0], p2[1],
                            stroke="#000", stroke_width=1, opacity=opacity
                        )
                    )

            c += dc

        d.append(group)
        
    except Exception as e:
        raise DrawingError(f"Failed to draw hatching: {e}")


# ---------------- Bearing section drawing ----------------

def create_scan_style_bearing_svg(part: str, d_mm: float, D_mm: float, B_mm: float, out_path: str):
    """
    Create bearing cross-section SVG with improved layout:
      - Wider rectangles for better proportions
      - Gap between ball circles
      - Realistic ball design with contact areas
    """
    try:
        # Validate dimensions first
        is_valid, error_msg = validate_bearing_dimensions(d_mm, D_mm, B_mm, part)
        if not is_valid:
            raise DrawingError(f"Invalid dimensions for part {part}: {error_msg}")

        # Scale - INCREASED for wider appearance
        S = 16.0  # Increased from 12.0
        d0 = d_mm * S
        D0 = D_mm * S
        B0 = B_mm * S * 1.4  # WIDER rectangle (40% wider)

        # Page
        W, H = 980, 720
        cx, cy = 0, 0
        panel_w, panel_h = 720, 580

        dr = draw.Drawing(W, H, origin="center")
        dr.append(draw.Rectangle(-W / 2, -H / 2, W, H, fill="white"))
        add_panel(dr, cx, cy, panel_w, panel_h)

        outline = {"stroke": "#000", "stroke_width": 2.6, "fill": "none"}

        # Outer envelope
        xL, xR = cx - B0 / 2, cx + B0 / 2
        yT, yB = cy - D0 / 2, cy + D0 / 2

        # Bore envelope (d)
        yTd, yBd = cy - d0 / 2, cy + d0 / 2

        # Outer border
        dr.append(draw.Rectangle(xL, yT, B0, D0, **outline))

        # Thick hatched slabs
        slab_h = max(64, (D0 - d0) * 0.24)
        top_slab_y = yT
        bot_slab_y = yB - slab_h

        hatch_rect(dr, xL, top_slab_y, B0, slab_h, spacing=10, opacity=0.45)
        hatch_rect(dr, xL, bot_slab_y, B0, slab_h, spacing=10, opacity=0.45)
        dr.append(draw.Rectangle(xL, top_slab_y, B0, slab_h, **outline))
        dr.append(draw.Rectangle(xL, bot_slab_y, B0, slab_h, **outline))

        # Middle clear region
        mid_top = top_slab_y + slab_h
        mid_bot = bot_slab_y
        dr.append(draw.Rectangle(xL, mid_top, B0, mid_bot - mid_top, fill="white", stroke="none"))

        # Balls with GAP between them - REALISTIC DESIGN
        ball_r = max(20, min(slab_h * 0.33, 34))
        
        # INCREASED horizontal spacing for gap
        bx1 = cx - B0 * 0.25  # Increased from 0.18
        bx2 = cx + B0 * 0.25  # Increased from 0.18
        by_top = top_slab_y + slab_h * 0.52
        by_bot = bot_slab_y + slab_h * 0.48

        # Draw realistic bearing balls with contact areas
        # Calculate the height and position for tangent rectangles
        # The rectangle should be tangent to the circles (touching at top and bottom)
        tangent_height = ball_r * 1.4  # Height where lines are tangent to circles
        
        # Top row - rectangle spanning full width with tangent lines
        top_rect_y = by_top - tangent_height / 2
        dr.append(draw.Rectangle(
            xL, top_rect_y, B0, tangent_height,
            fill="white", stroke="none"
        ))
        # Draw the tangent lines (top and bottom edges of the rectangle)
        dr.append(draw.Line(xL, top_rect_y, xR, top_rect_y, stroke="#000", stroke_width=1.8))
        dr.append(draw.Line(xL, top_rect_y + tangent_height, xR, top_rect_y + tangent_height, stroke="#000", stroke_width=1.8))
        
        # Bottom row - rectangle spanning full width with tangent lines
        bot_rect_y = by_bot - tangent_height / 2
        dr.append(draw.Rectangle(
            xL, bot_rect_y, B0, tangent_height,
            fill="white", stroke="none"
        ))
        # Draw the tangent lines (top and bottom edges of the rectangle)
        dr.append(draw.Line(xL, bot_rect_y, xR, bot_rect_y, stroke="#000", stroke_width=1.8))
        dr.append(draw.Line(xL, bot_rect_y + tangent_height, xR, bot_rect_y + tangent_height, stroke="#000", stroke_width=1.8))
        
        # Now draw the balls on top
        for (bx, by) in [(bx1, by_top), (bx2, by_top), (bx1, by_bot), (bx2, by_bot)]:
            # Outer circle (ball outline)
            dr.append(draw.Circle(bx, by, ball_r, stroke="#000", stroke_width=2.2, fill="white"))
        
        # Add vertical edge lines inside the slabs (bearing race walls)
        edge_inset = 2  # Small inset from edges to make lines visible
        # Top slab edges
        dr.append(draw.Line(xL + edge_inset, top_slab_y, xL + edge_inset, top_slab_y + slab_h, 
                          stroke="#000", stroke_width=2.2))
        dr.append(draw.Line(xR - edge_inset, top_slab_y, xR - edge_inset, top_slab_y + slab_h, 
                          stroke="#000", stroke_width=2.2))
        # Bottom slab edges
        dr.append(draw.Line(xL + edge_inset, bot_slab_y, xL + edge_inset, bot_slab_y + slab_h, 
                          stroke="#000", stroke_width=2.2))
        dr.append(draw.Line(xR - edge_inset, bot_slab_y, xR - edge_inset, bot_slab_y + slab_h, 
                          stroke="#000", stroke_width=2.2))

        # Dimensions - with gap offset from borders
        gap = 8  # Small gap between extension lines and rectangle borders
        
        dim_v(
            dr,
            xR + 120,
            yT,
            yB,
            f"Ø {fmt_mm(D_mm)} mm",
            ext_from_x=xR + gap,
            text_size=24,
            side="left",
        )

        dim_v(
            dr,
            xL - 120,
            mid_top,
            mid_bot,
            f"Ø {fmt_mm(d_mm)} mm",
            ext_from_x=xL - gap,
            text_size=24,
            side="right",
        )

        dim_h(
            dr,
            yT - 90,
            xL,
            xR,
            f"{fmt_mm(B_mm)} mm",
            ext_from_y=yT - gap,
            text_size=24,
        )

        # Part label
        dr.append(draw.Text(str(part), 22, cx, -H / 2 + 48, text_anchor="middle", fill="#000"))
        
        # Save with error handling
        try:
            dr.save_svg(out_path)
        except Exception as e:
            raise DrawingError(f"Failed to save SVG to {out_path}: {e}")
            
    except DrawingError:
        raise
    except Exception as e:
        raise DrawingError(f"Unexpected error creating SVG for part {part}: {e}")


# ---------------- Main ----------------

def main():
    """Main execution with comprehensive error handling"""
    print("=" * 60)
    print("BEARING SVG GENERATOR")
    print("=" * 60)
    
    total_rows = 0
    generated = 0
    skipped = 0
    errors = []

    try:
        # Setup output directory
        try:
            os.makedirs(OUT_DIR, exist_ok=True)
            log_success(f"Output directory ready: {OUT_DIR}/")
        except Exception as e:
            log_error(f"Could not create output directory '{OUT_DIR}'", e)
            return 1

        # Check CSV file exists
        csv_path = "bearings.csv"
        if not os.path.exists(csv_path):
            log_error(f"CSV file not found: {csv_path}")
            print("\nPlease ensure 'bearings.csv' is in the current directory.")
            return 1

        log_success(f"Found CSV file: {csv_path}")

        # Read and validate CSV
        try:
            with open(csv_path, newline="", encoding="utf-8-sig") as f:
                reader = csv.DictReader(f)
                
                if not reader.fieldnames:
                    log_error("CSV file appears to be empty or has no headers")
                    return 1
                
                headers_norm = [norm_key(h) for h in reader.fieldnames]
                print(f"\nCSV Headers: {', '.join(headers_norm)}")

                # Validate required headers
                required = {"part_number", "type", "id", "od", "width"}
                missing = required - set(headers_norm)
                if missing:
                    log_error(f"Missing required CSV headers: {sorted(missing)}")
                    print(f"Required headers: {sorted(required)}")
                    print(f"Found headers: {sorted(headers_norm)}")
                    return 1

                log_success("All required headers present")
                print("\nProcessing rows...\n")

                # Process each row
                for row_num, row in enumerate(reader, start=2):  # Start at 2 (header is row 1)
                    total_rows += 1
                    
                    try:
                        # Normalize row keys
                        row = {norm_key(k): v for k, v in row.items()}

                        # Get part number
                        part = str(row.get("part_number", "")).strip()
                        if not part:
                            log_warning(f"Row {row_num}: Skipping row with empty part number")
                            skipped += 1
                            continue

                        # Extract dimensions with error handling
                        try:
                            d_mm = to_mm(row.get("id"))
                            D_mm = to_mm(row.get("od"))
                            B_mm = to_mm(row.get("width"))
                        except CSVValidationError as e:
                            log_error(f"Row {row_num} (Part: {part}): {e}")
                            errors.append((part, str(e)))
                            skipped += 1
                            continue

                        # Generate SVG
                        out_path = os.path.join(OUT_DIR, f"{part}.svg")
                        
                        try:
                            create_scan_style_bearing_svg(part, d_mm, D_mm, B_mm, out_path)
                            generated += 1
                            log_success(f"Generated: {out_path}")
                            
                        except DrawingError as e:
                            log_error(f"Row {row_num} (Part: {part}): Drawing failed", e)
                            errors.append((part, str(e)))
                            skipped += 1
                            continue

                    except Exception as e:
                        log_error(f"Row {row_num}: Unexpected error", e)
                        errors.append((f"Row {row_num}", str(e)))
                        skipped += 1
                        continue

        except FileNotFoundError:
            log_error(f"Could not open file: {csv_path}")
            return 1
        except csv.Error as e:
            log_error(f"CSV parsing error: {e}")
            return 1
        except Exception as e:
            log_error(f"Unexpected error reading CSV", e)
            traceback.print_exc()
            return 1

    except KeyboardInterrupt:
        print("\n\n⚠️  Process interrupted by user")
        return 130
    except Exception as e:
        log_error("Unexpected fatal error", e)
        traceback.print_exc()
        return 1

    # Print summary
    print("\n" + "=" * 60)
    print("SUMMARY")
    print("=" * 60)
    print(f"Total rows processed: {total_rows}")
    print(f"✓ Successfully generated: {generated}")
    if skipped > 0:
        print(f"⚠️  Skipped: {skipped}")
    
    if errors:
        print(f"\n❌ Errors encountered: {len(errors)}")
        print("\nError details:")
        for part, error in errors[:10]:  # Show first 10 errors
            print(f"  • {part}: {error}")
        if len(errors) > 10:
            print(f"  ... and {len(errors) - 10} more errors")
    
    print("=" * 60)
    
    if generated > 0:
        print(f"\n✓ SVG files saved in: {OUT_DIR}/")
        return 0
    else:
        print("\n❌ No SVG files were generated")
        return 1


if __name__ == "__main__":
    sys.exit(main())