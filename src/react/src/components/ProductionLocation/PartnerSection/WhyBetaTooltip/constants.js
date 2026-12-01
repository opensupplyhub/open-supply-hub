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
// does not flash as the pointer crosses the field's title row. Focus and
// tap open at once (OSDEV-3940 decision).
export const WHY_BETA_ENTER_DELAY_MS = 150;
