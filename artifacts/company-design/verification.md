# Company entry redesign

## Playwright captures

All captures use an isolated local instance and fictional company data. Registration captures show the full document at each viewport width.

| View | Desktop | Mobile |
| --- | --- | --- |
| Original combined entry | [1440 × 900](before-1440x900.png) | [390 × 844](before-390x844.png) |
| Updated sign-in | [2048 × 1166](signin-2048x1166.png), [1440 × 900](signin-1440x900.png), [1280 × 720](signin-1280x720.png) | [390 × 844](signin-390x844.png) |
| Step 1 · Company | [1440 × 900](step-1-1440x900.png) | [390 × 844](step-1-390x844.png) |
| Step 2 · AI setup | [1440 × 900](step-2-1440x900.png) | [390 × 844](step-2-390x844.png) |
| Step 3 · Team | [1440 × 900](step-3-1440x900.png) | [390 × 844](step-3-390x844.png) |

## Browser checks

- Sign-in renders one form with 48px-high controls. Email and the password wrapper have 1px borders at rest and a violet focus outline. Keyboard navigation, password visibility, slow submit, duplicate-submit prevention, retained email on error, retry and the workspace redirect passed.
- Registration replaces sign-in and supports browser Back, Forward and refresh. In-progress account fields are retained in memory on Back and Forward, excluding the password. Server-saved setup resumes after refresh.
- Both import flows passed, including invalid-file feedback and applying reviewed data. The supplier preview was retained when moving Back and returning to AI setup.
- An invited employee joined after refreshing the invitation, and the owner's permission revocation took effect in the employee session. Solo setup and demo isolation passed.
- English, Azerbaijani and Russian entry layouts had no horizontal overflow. The 320px sign-in check also passed. Browser autocomplete attributes were verified. A saved password-manager account was unavailable in the isolated browser profile.
- The separate admin login and authenticated workspace opened in Chromium. The first cold-start run exposed a concurrent `google.auth` import error in existing workspace endpoints. The repeatable isolated browser check preloaded those modules before serving requests. No workspace endpoint was edited.
- All 166 Python tests passed. JavaScript syntax and Git whitespace checks passed. The CSS build completed with the installed daisyUI optimizer's two existing `join` warnings.

## Layout and scope

The brief's compact fallback uses a 432 × 566px sign-in frame at 1440 × 900 with 366px fields. The requested 1120px desktop split, navy comparison preview and two-column registration grid would require layout styling outside the approved primitives. At 390px, the frame is 358px wide with 292px fields. The page uses the installed daisyUI components and existing workspace theme.

Changed files are `company.html`, `pages/company.js`, `pages/company-copy.js`, and the generated daisyUI stylesheet. The company login and onboarding continue to call the existing APIs. Google sign-in, password recovery, logo upload and invitations to a second owner require backend support. Mailbox authorization remains in workspace settings. 
