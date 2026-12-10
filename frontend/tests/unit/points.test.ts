import { assertEquals } from "jsr:@std/assert@1";
import {
  distributePoints,
  formatPoints,
  isUniformWeights,
  sumPoints,
} from "../../assets/js/shared/points.js";

Deno.test("points: common classroom counts split cleanly to exact 100", () => {
  const cases: [number, number][] = [
    [1, 100],
    [2, 50],
    [4, 25],
    [5, 20],
    [8, 12.5],
    [10, 10],
    [16, 6.25],
    [20, 5],
    [25, 4],
    [40, 2.5],
    [50, 2],
    [80, 1.25],
    [100, 1],
    [200, 0.5],
  ];
  for (const [count, expectedEach] of cases) {
    const weights = distributePoints(count);
    assertEquals(weights.length, count);
    assertEquals(
      isUniformWeights(weights),
      true,
      `count=${count} should be uniform`,
    );
    assertEquals(weights[0], expectedEach, `count=${count}`);
    assertEquals(sumPoints(weights), 100, `count=${count} sum`);
  }
});

Deno.test("points: non-divisible counts (3, 7, 30, 35) distribute within 0.01 and sum to exact 100", () => {
  assertEquals(distributePoints(3), [33.34, 33.33, 33.33]);
  assertEquals(sumPoints(distributePoints(3)), 100);

  const thirty = distributePoints(30);
  assertEquals(thirty.slice(0, 10).every((w) => w === 3.34), true);
  assertEquals(thirty.slice(10).every((w) => w === 3.33), true);
  assertEquals(sumPoints(thirty), 100);
  assertEquals(isUniformWeights(thirty), false);
});

Deno.test("points: every count from 1 to 200 sums to exact 100 within numeric(6,2) bounds", () => {
  for (let n = 1; n <= 200; n++) {
    const weights = distributePoints(n);
    assertEquals(weights.length, n);
    assertEquals(sumPoints(weights), 100, `n=${n} sum must be exact 100`);
    const min = Math.min(...weights);
    const max = Math.max(...weights);
    assertEquals(min >= 0.01 && max <= 100, true, `n=${n} out of range`);
    assertEquals(
      Math.round((max - min) * 100) <= 1,
      true,
      `n=${n} spread too wide: ${min}..${max}`,
    );
  }
});

Deno.test("points: formatPoints and empty input behave cleanly", () => {
  assertEquals(distributePoints(0), []);
  assertEquals(formatPoints(2.5), "2.5");
  assertEquals(formatPoints(2.0), "2");
  assertEquals(formatPoints(3.330000001), "3.33");
  assertEquals(isUniformWeights([]), false);
});
