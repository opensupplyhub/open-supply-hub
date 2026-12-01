import { listUploadTroubleshootingEmail } from '../../../../util/constants';

export const WHY_BETA_TITLE = 'Why beta?';

export const WHY_BETA_BODY =
    'This is one of the first public climate datasets we are adding to ' +
    'Open Supply Hub. We are still working on the best way to display ' +
    'climate data on facility profiles, and your feedback will help ' +
    'shape it.';

export const WHY_BETA_LINK_TEXT = 'Send us your suggestions';

export const WHY_BETA_LINK_HREF = `mailto:${listUploadTroubleshootingEmail}?subject=Spotlight%20beta%20data%20feedback`;

// How long the pointer rests on the chip before the tooltip opens, so it
// does not flash as the pointer crosses the field's title row. A tap, a
// click, Enter and Space open at once; focus alone does not open it
// (OSDEV-3940 decisions).
export const WHY_BETA_ENTER_DELAY_MS = 150;

// How far a finger may drift during a tap on the chip before the touch is
// taken for a scroll instead.
export const TAP_SLOP_PX = 10;
