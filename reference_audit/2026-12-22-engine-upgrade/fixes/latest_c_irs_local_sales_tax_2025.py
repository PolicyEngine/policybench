"""The IRS's 2025 optional local sales tax tables, held for 2026.

Rule: a reference rests on amounts published before the 2026-07-03 reference freeze.
The optional local sales tax tables for 2026 are the 2025 tables the IRS printed in the
2025 Instructions for Schedule A (IRS directory date 2025-12-18), the last it published
before that day. The state tables have been held the same way since 2026-09-22, but
their module (reference_audit/2026-09-28/fixes/latest_c_irs_sales_tax_2025.py) doesn't
reach the local ones.

Source: Optional Local Sales Tax Tables, 2025 Instructions for Schedule A (Form 1040),
https://www.irs.gov/pub/irs-prior/i1040sca--2025.pdf#page=18

What the engine carries (policyengine-us 2.247.2, tax.yaml beside this parameter):
  * 2025: the four tables, A to D, as printed. TABLES below holds the same 456 amounts,
    so the module stops if the engine's 2025 tables ever change.
  * 2026: every amount raised by gov.irs.uprating, a projected index and not an IRS
    publication. Table A's first amount, $56, becomes $57.30.
  * NONE: zeros, for a place with no local table. The module checks that they are there
    and are zeros, and leaves them alone.

The module checks all of this before it changes anything. It stops by raising Refusal,
which Python still does when it runs with its assertions off.

What it moves: line 6 of the IRS's sales tax worksheet (local_sales_tax) for households
in the states whose residents use these tables, and through it the federal deduction for
state and local taxes of those who deduct sales tax. The local rate stays the one in
force in 2026. The table each place uses doesn't change.
"""

from policyengine_core.parameters import Parameter, ParameterNode
from policyengine_core.reforms import Reform

FIX_ID = "latest_c_irs_local_sales_tax_2025"
DESCRIPTION = "IRS 2025 optional local sales tax tables held for 2026"
# For a 1% local rate, in dollars. One line per family size, 1 to 6 ("over 5"), and one
# amount per income row, 1 (under $20,000) to 19 ($300,000 or more).
TABLES = {
    "A": (
        "56 77 87 95 103 109 115 120 125 132 140 148 155 161 169 176 182 188 216",
        "65 88 101 110 119 126 133 139 145 152 162 171 179 187 194 202 210 217 250",
        "70 96 110 120 129 137 145 151 158 167 177 187 195 203 212 220 229 237 272",
        "75 104 117 128 138 146 154 161 169 178 189 199 208 216 225 235 244 252 290",
        "79 109 123 134 145 154 162 170 177 187 198 209 218 227 237 247 256 265 305",
        "84 116 131 144 154 165 174 182 189 199 211 223 234 244 253 264 274 283 326",
    ),
    "B": (
        "69 93 105 115 123 130 136 142 148 155 165 174 181 188 195 203 210 217 248",
        "82 112 125 136 146 154 162 170 177 186 196 206 215 223 233 242 250 258 295",
        "92 124 139 151 162 173 181 189 196 206 218 230 240 249 258 268 278 286 327",
        "100 134 150 164 176 186 195 204 212 222 236 248 258 268 278 289 300 309 352",
        "106 142 159 174 187 197 207 216 224 236 250 263 274 284 296 308 318 328 374",
        "115 154 174 189 202 214 224 235 244 256 270 284 297 309 320 333 344 355 405",
    ),
    "C": (
        "88 119 133 144 154 164 172 179 186 195 206 216 225 234 243 252 261 269 306",
        "107 142 159 174 186 196 206 214 223 234 248 260 271 281 291 303 313 323 368",
        "119 159 179 194 207 219 231 240 249 261 276 289 303 314 326 338 349 361 409",
        "129 173 193 210 224 238 249 260 270 283 299 314 327 339 352 366 379 390 444",
        "138 184 206 223 240 253 265 276 287 301 318 334 348 362 375 389 402 415 471",
        "150 200 223 243 260 275 288 301 312 327 345 363 378 393 407 422 437 451 512",
    ),
    "D": (
        "62 85 96 107 115 122 129 135 141 148 157 167 175 183 190 198 206 213 255",
        "69 94 108 119 128 136 144 150 157 166 177 186 195 203 212 221 230 238 284",
        "73 102 115 127 136 145 153 160 168 177 188 199 208 217 226 237 246 254 304",
        "77 106 121 133 143 152 160 169 176 185 197 208 218 227 238 248 257 266 318",
        "79 110 125 137 148 158 167 175 183 192 205 216 226 237 247 257 267 276 330",
        "83 116 131 144 156 167 176 184 192 202 215 227 238 249 259 270 280 290 347",
    ),
}
# The engine's filler for a place with no local table.
NO_TABLE = "NONE"
SIZES = [str(size) for size in range(1, 7)]
ROWS = [str(row) for row in range(1, 20)]


class Refusal(Exception):
    """The engine's tables aren't the ones this module was written for."""


def _require(held, *about):
    if not held:
        raise Refusal(f"{FIX_ID} stops: {' '.join(map(str, about))}")


def _children(node, names, *where):
    """The node's children, once it has just these."""
    _require(isinstance(node, ParameterNode), *where, "holds no rows")
    carried = {str(name) for name in node.children}
    changed = sorted(carried ^ set(names))
    _require(not changed, *where, "gained or lost", changed)
    return node.children


def _cells(tables, letter):
    """One table's amounts, by family size and then by income row."""
    by_size = _children(tables[letter], SIZES, "table", letter)
    for size in SIZES:
        by_row = _children(by_size[size], ROWS, "table", letter, "size", size)
        for row in ROWS:
            where = f"table {letter}, size {size}, row {row}"
            _require(isinstance(by_row[row], Parameter), where, "isn't one amount")
            yield where, by_row[row]


def _carries(parameter, year, amount, where):
    carried = parameter(f"{year}-01-01")
    same = carried is not None and abs(carried - amount) < 1e-9
    _require(same, where, "is", carried, "in", year, "and not", amount)


def _convention(parameters):
    itemized = parameters.gov.irs.deductions.itemized
    table = itemized.salt_and_real_estate.local_sales_tax_table.tax
    tables = _children(table, [*TABLES, NO_TABLE], "the set of tables")
    held = []
    # Every amount is checked before any is changed.
    for letter, sizes in TABLES.items():
        printed = [float(amount) for line in sizes for amount in line.split()]
        cells = list(_cells(tables, letter))
        for (where, parameter), amount in zip(cells, printed, strict=True):
            _carries(parameter, 2025, amount, where)
            held.append((parameter, amount))
    _require(len(held) == 456, "the tables hold", len(held), "amounts")
    for where, parameter in _cells(tables, NO_TABLE):
        for year in (2025, 2026):
            _carries(parameter, year, 0, where)
    for parameter, amount in held:
        parameter.update(period="2026", value=amount)
    return parameters


class reform(Reform):
    def apply(self):
        self.modify_parameters(_convention)
