// Copyright 2026 Softwell S.r.l. - Genro Team
// SPDX-License-Identifier: Apache-2.0
import {test} from 'node:test';
import {getUuid} from '@genrojs/toolbox';
import {checkGenerator, checkVectors} from './uid-checks.js';

test('getUuid matches Python and Rust at base62 boundaries', checkVectors);
test('public getUuid uses the system clock and nine Web Crypto bytes', () => checkGenerator(getUuid));
