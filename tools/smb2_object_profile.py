"""Instruction annotations for SMB2's original object-array operands.

The caller has assembled and byte-verified the pinned disassembly. Emit facts
about operand ownership, not copied guest code. Aliased player/object arrays
share their physical base; index -1 remains the native player field.
"""
import re

FIELDS = '''ObjectXHi ObjectYHi ObjectXLo ObjectYLo ObjectXVelocity ObjectYVelocity
EnemyState EnemyCollision ObjectAttributes EnemyMovementDirection EnemyVariable
ObjectTimer1 ObjectType ObjectAnimationTimer ObjectBeingCarriedTimer EnemyArray_B1
ObjectXSubpixel ObjectYSubpixel ObjectLock ObjectProjectileTimer ObjectStunTimer
EnemyRawDataOffset ObjectShakeTimer ObjectTimer2 ObjectFlashTimer EnemyHP
EnemyArray_46E EnemyArray_477 EnemyArray_480 ObjectHitbox EnemyArray_492
EnemyArray_SpawnsDoor ObjectNonSticky ObjectXAcceleration ObjectYAcceleration EndOfLevelDoorPage'''.split()
ALIASES = dict(zip('''PlayerXHi PlayerYHi PlayerXLo PlayerYLo PlayerXVelocity
PlayerYVelocity PlayerState PlayerCollision PlayerAttributes PlayerMovementDirection
PlayerXSubpixel PlayerYSubpixel PlayerLock PlayerXAcceleration PlayerYAcceleration'''.split(),
'''ObjectXHi ObjectYHi ObjectXLo ObjectYLo ObjectXVelocity ObjectYVelocity EnemyState
EnemyCollision ObjectAttributes EnemyMovementDirection ObjectXSubpixel ObjectYSubpixel
ObjectLock ObjectXAcceleration ObjectYAcceleration'''.split()))
LIMITS = {
    ('AreaMainRoutine_CalculateScreenBoundaryRight','LDX',8):0,
    ('CheckObjectHorizontalSpawnBoundaries_InitializePage_RegularObject','LDX',4):0,
    ('CheckObjectVerticalSpawnBoundaries_InitializePage_RegularObject','LDX',4):0,
    ('loc_BANK0_9076','CPX',9):1,
    ('CreateEnemy_TryAllSlots_Bank1','LDY',8):0,('CreateEnemy_Bank1','LDY',5):0,
    ('DoorAnimation','LDY',8):0,('DoorAnimation_Bank2','LDY',8):0,
    ('EnemyInit_Key','LDY',5):0,('EnemyInit_CrystalBallStarmanStopwatch','LDY',5):0,
    ('AttachObjectToBirdo','LDY',5):0,
    ('CreateEnemy_TryAllSlots','LDY',8):0,('CreateEnemy','LDY',5):0,
    ('ExplodeNearbyBlocks_DestroyBlock_UpdatePPU','LDX',8):0,
    ('DestroyOnscreenEnemies','LDX',8):0,
}
SITES = {
    ('EnemyBehavior_PickUpMushroom','LDX','EnemyVariable'):'mushroom_identity',
    ('loc_BANK0_917C','LDY','ObjectType'):'carried_door_type',
    ('EnemyCollisionBehavior_Door','LDA','ObjectType'):'carried_subspace_door_type',
    ('DoorAnimation_Loop','LDA','EnemyState'):'door_cleanup',
    ('DoorAnimation_Loop_Bank2','LDA','EnemyState'):'door_cleanup_copy',
    ('DoorAnimation_LoopNext','STA','ObjectType'):'door_created',
    ('DoorAnimation_LoopNext_Bank2','STA','ObjectType'):'door_created_copy',
}

def emit(root, ram, listing):
    records = {}
    bank = None
    label_now=''
    limits={}
    sites={}
    player_axis=False
    for line in listing.splitlines():
        m = re.search(r'\.include "src/prg-([0-9a-f])-([0-9a-f]).asm"', line)
        if m: bank = int(m[1], 16)//2;player_axis=False
        m=re.match(r'^([0-9A-F]{5})\s+(\w+):\s*$',line)
        if m:
            label_now=m[2]
            if label_now=='ApplyPlayerPhysics':player_axis=True
            if label_now=='JumpthroughTileCollisionTable':player_axis=False
        m=re.match(r'^([0-9A-F]{5}) ([0-9A-F]{2}) ([0-9A-F]{2})\s+(LDX|LDY|CPX|CPY) #\$([0-9A-F]{2})',line)
        if m and bank is not None:
            addr,opcode,operand,op,value=m.groups();key=(label_now,op,int(value,16))
            if key in LIMITS:
                offset=bank*0x4000+(int(addr,16)&0x3fff)+1
                limits[key]=(offset,int(operand,16),LIMITS[key])
        m = re.match(r'^([0-9A-F]{5}) ((?:[0-9A-F]{2} ){1,3})\s+([A-Z]{3})(?:_\w+)?\s+([A-Za-z_][\w]*)([^;]*)', line)
        if not m or bank is None: continue
        address, encoded, op, label, suffix = m.groups()
        field = ALIASES.get(label, label)
        # This original routine uses X=0/10 to choose the player's X/Y axis.
        # Its indexed player labels do not denote a player/enemy slot array.
        if player_axis and label in ALIASES:continue
        if field not in FIELDS or op not in ('LDA','LDX','LDY','STA','STX','STY','ADC','SBC','CMP','CPX','CPY','BIT','AND','ORA','EOR','INC','DEC','ASL','LSR','ROL','ROR'): continue
        # A field named after '#' is an address constant, not a RAM operand.
        code = bytes.fromhex(encoded)
        if len(code) not in (2,3): raise ValueError(line)
        offset = bank*0x4000+(int(address,16)&0x3fff)
        site=SITES.get((label_now,op,label))
        if site:
            assert site not in sites,line
            sites[site]=offset
        flags = FIELDS.index(field)+1
        if len(code)==2: flags |= 0x80
        assert offset not in records or records[offset] == flags, line
        records[offset] = flags
    assert len(records)>1000, f'Only {len(records)} object operands found'
    assert limits.keys()==LIMITS.keys(),LIMITS.keys()-limits.keys()
    assert set(sites)==set(SITES.values()),set(SITES.values())-set(sites)
    out=['/* Generated verified operand annotations; see tools/smb2_object_profile.py. */','#pragma once',
         '#define SMB2_OBJECT_FIELDS(X) \\']
    out += ['    X('+f+')'+(' \\' if i+1<len(FIELDS) else '') for i,f in enumerate(FIELDS)]
    out += ['typedef struct {uint32_t offset;uint8_t field;} Smb2ObjectOperand;',
            'static const Smb2ObjectOperand smb2_object_operands[] = {']
    out += [f'    {{0x{offset:05X},0x{flags:02X}}},' for offset,flags in sorted(records.items())]
    out += ['};','']
    out += [f'#define SMB2_COOP_SITE_{name} 0x{offset:05X}u' for name,offset in sorted(sites.items())]
    out += ['']
    out += ['typedef struct {uint32_t offset;uint8_t original,count;} Smb2ObjectLimit;',
            'static const Smb2ObjectLimit smb2_object_limits[] = {']
    out += [f'    {{0x{offset:05X},0x{old:02X},{count}}},' for offset,old,count in sorted(limits.values())]
    out += ['};','']
    (root/'smb2_object_views.h').write_text('\n'.join(out),newline='\n')
    print(f'Wrote {len(records)} original object operand annotations')
