// Thin C layer over cubiomes, exposing a flat API that Python calls via ctypes.
// Every call builds its own Generator, so calls are independent and thread-safe.

#include <stdlib.h>
#include <string.h>
#include <math.h>

#include "generator.h"
#include "finders.h"
#include "biomenoise.h"
#include "util.h"

static Generator *new_overworld(int mc, uint64_t seed)
{
    Generator *g = (Generator *) malloc(sizeof(Generator));
    if (!g) return NULL;
    setupGenerator(g, mc, 0);
    applySeed(g, DIM_OVERWORLD, seed);
    return g;
}

int adv_str2mc(const char *s) { return str2mc(s); }
const char *adv_mc2str(int mc) { return mc2str(mc); }
const char *adv_biome_name(int mc, int id) { return biome2str(mc, id); }
const char *adv_struct_name(int st) { return struct2str(st); }

// Fills out[256*3] with cubiomes' default biome colours (RGB).
void adv_biome_colors(unsigned char *out)
{
    unsigned char c[256][3];
    initBiomeColors(c);
    memcpy(out, c, sizeof(c));
}

// Surface height and surface biome on a w*h grid at 1:4 scale.
// (x4, z4) is the north-west corner in 1:4 coordinates (block / 4).
// heights[j*w+i] is an approximate surface Y in blocks, biomes[j*w+i] a biome id.
int adv_area(int mc, uint64_t seed, int x4, int z4, int w, int h,
             int *biomes, float *heights)
{
    Generator *g = new_overworld(mc, seed);
    if (!g) return -1;

    SurfaceNoise sn;
    initSurfaceNoise(&sn, DIM_OVERWORLD, seed);

    int err = mapApproxHeight(heights, NULL, g, &sn, x4, z4, w, h);
    if (err) { free(g); return err; }

    for (int j = 0; j < h; j++)
    {
        for (int i = 0; i < w; i++)
        {
            float y = heights[j*w + i];
            // Sample the biome at the surface (1:4 vertical scale) so that
            // cave biomes are not picked up under mountains.
            int y4 = (int) floorf(y / 4.0f);
            if (mc < MC_1_18) y4 = 15;
            biomes[j*w + i] = getBiomeAt(g, 4, x4 + i, y4, z4 + j);
        }
    }
    free(g);
    return 0;
}

// Biome at block resolution (voronoi) at a given block Y.
int adv_biome_at(int mc, uint64_t seed, int x, int y, int z)
{
    Generator *g = new_overworld(mc, seed);
    if (!g) return -1;
    int id = getBiomeAt(g, 1, x, y, z);
    free(g);
    return id;
}

// World spawn (approximate search, as in cubiomes' getSpawn).
int adv_spawn(int mc, uint64_t seed, int *x, int *z)
{
    Generator *g = new_overworld(mc, seed);
    if (!g) return -1;
    Pos p = getSpawn(g);
    *x = p.x;
    *z = p.z;
    free(g);
    return 0;
}

static const int OVERWORLD_STRUCTS[] = {
    Village, Desert_Pyramid, Jungle_Temple, Swamp_Hut, Igloo, Ocean_Ruin,
    Shipwreck, Monument, Mansion, Outpost, Ruined_Portal, Ancient_City,
    Trail_Ruins, Trial_Chambers,
};

// Overworld structures whose generation attempt lies within `radius` blocks
// of (x, z) and passes the biome (and, for 1.18+, rough terrain) checks.
// Returns the number of structures written (at most maxn).
int adv_structures(int mc, uint64_t seed, int x, int z, int radius,
                   int *types, int *xs, int *zs, int maxn)
{
    Generator *g = new_overworld(mc, seed);
    if (!g) return -1;

    int n = 0;
    long r2 = (long) radius * radius;
    int nst = (int) (sizeof(OVERWORLD_STRUCTS) / sizeof(OVERWORLD_STRUCTS[0]));

    for (int s = 0; s < nst && n < maxn; s++)
    {
        int st = OVERWORLD_STRUCTS[s];
        StructureConfig sc;
        if (!getStructureConfig(st, mc, &sc)) continue;
        if (sc.dim != DIM_OVERWORLD) continue;

        int rs = sc.regionSize * 16;
        int rx0 = floordiv(x - radius, rs), rx1 = floordiv(x + radius, rs);
        int rz0 = floordiv(z - radius, rs), rz1 = floordiv(z + radius, rs);

        for (int rz = rz0; rz <= rz1 && n < maxn; rz++)
        {
            for (int rx = rx0; rx <= rx1 && n < maxn; rx++)
            {
                Pos p;
                if (!getStructurePos(st, mc, seed, rx, rz, &p)) continue;
                long dx = p.x - x, dz = p.z - z;
                if (dx*dx + dz*dz > r2) continue;
                if (!isViableStructurePos(st, g, p.x, p.z, 0)) continue;
                if (mc >= MC_1_18 && !isViableStructureTerrain(st, g, p.x, p.z))
                    continue;
                types[n] = st;
                xs[n] = p.x;
                zs[n] = p.z;
                n++;
            }
        }
    }
    free(g);
    return n;
}
