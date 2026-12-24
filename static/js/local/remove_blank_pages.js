// Remove blank pages, in the browser: app/actions/remove_blank_pages.py. A
// page whose only marks are pictures is settled once those are read.
const LocalRemoveBlank = {
  DEFAULTS: { scans: true },
  DARK: 128,
  INK_SHARE: 0.002,
  MAX_DEPTH: 12,
  WHITE: { g: "1" , rg: "1 1 1" , k: "0 0 0 0" },

  colour( pdf , value ) {
    const space = pdf.resolve( value );
    if ( Array.isArray( space ) ) {
      const family = pdf.resolve( space[ 0 ] );
      if ( family === "/ICCBased" && space.length === 2 ) return { 1: "gray" , 3: "rgb" }[ pdf.get( space[ 1 ] , "/N" ) ] || "";
      return { "/CalGray": "gray" , "/CalRGB": "rgb" }[ family ] || "";
    }
    return { "/DeviceGray": "gray" , "/DeviceRGB": "rgb" }[ space ] || "";
  },

  // Whether a picture's samples can say if it is an empty sheet.
  readable( pdf , ref ) {
    const kind = this.colour( pdf , pdf.raw( ref , "/ColorSpace" ) );
    if ( pdf.get( ref , "/ImageMask" ) || !kind || pdf.get( ref , "/Decode" ) !== null ) return false;
    const bits = pdf.get( ref , "/BitsPerComponent" ) || 0;
    return bits === 8 || ( bits === 1 && kind === "gray" );
  },

  empty( data , bits ) {
    let dark = 0;
    if ( bits === 1 ) {
      for ( const byte of data ) for ( let rest = ~byte & 255 ; rest ; rest &= rest - 1 ) dark += 1;
      return data.length > 0 && dark < data.length * 8 * this.INK_SHARE;
    }
    for ( const byte of data ) if ( byte < this.DARK ) dark += 1;
    return data.length > 0 && dark < data.length * this.INK_SHARE;
  },

  // Whether nothing data draws can be seen, but for the pictures it adds to
  // pictures.
  blank( pdf , data , resources , pictures , depth ) {
    let fill = false;
    let stroke = false;
    let hidden = false;
    const stack = [];
    for ( const { op , operands } of WmContent.parse( data ) ) {
      const low = op.toLowerCase();
      if ( op === "q" ) stack.push( [ fill , stroke , hidden ] );
      else if ( op === "Q" ) { if ( stack.length ) [ fill , stroke , hidden ] = stack.pop(); }
      else if ( this.WHITE[ low ] ) {
        const white = operands.map( ( one ) => one.v ).join( " " ) === this.WHITE[ low ];
        if ( op === low ) fill = white; else stroke = white;
      } else if ( [ "cs" , "sc" , "scn" ].includes( low ) ) {
        if ( op === low ) fill = false; else stroke = false;
      } else if ( op === "Tr" && operands.length ) hidden = operands[ 0 ].v === 3;
      else if ( [ "f" , "F" , "f*" ].includes( op ) ) { if ( !fill ) return false; }
      else if ( [ "S" , "s" ].includes( op ) ) { if ( !stroke ) return false; }
      else if ( [ "B" , "B*" , "b" , "b*" ].includes( op ) ) { if ( !fill || !stroke ) return false; }
      else if ( [ "Tj" , "TJ" , "'" , '"' ].includes( op ) ) {
        const shown = operands[ operands.length - 1 ];
        const pieces = !shown ? [] : shown.k === "arr" ? shown.v : [ shown ];
        if ( !hidden && pieces.some( ( one ) => one.k === "str" && one.v.some( ( code ) => code !== 32 && code !== 0 ) ) ) return false;
      } else if ( op === "sh" || op === "INLINE IMAGE" ) return false;
      else if ( op === "Do" && operands.length ) {
        const ref = pdf.raw( pdf.get( resources , "/XObject" ) , String( operands[ 0 ].v ) );
        if ( ref === null || !pdf.isStream( ref ) ) continue;
        if ( pdf.get( ref , "/Subtype" ) === "/Form" ) {
          const inside = pdf.data( ref );
          const own = pdf.get( ref , "/Resources" );
          if ( depth >= this.MAX_DEPTH || inside === null || !this.blank( pdf , inside , own === null ? resources : own , pictures , depth + 1 ) ) return false;
        } else if ( !pictures || !this.readable( pdf , ref ) ) return false;
        else pictures.add( ref );
      }
    }
    return true;
  },

  async run( qpdf , source , work , options , hooks , sourceName ) {
    options = Object.assign( {} , this.DEFAULTS , options );
    hooks.progress( 0 , "" );
    const pdf = LocalText.load( qpdf , source );
    const pageCount = pdf.pageRefs.length;
    // For each page the pictures it hangs on, or null when it is not blank.
    const waiting = pdf.pageRefs.map( ( ref , index ) => {
      const marks = LocalDrawing.list( pdf , pdf.raw( ref , "/Annots" ) );
      if ( marks.some( ( one ) => LocalDrawing.isDict( pdf.resolve( one ) ) && ![ "/Link" , "/Popup" ].includes( pdf.get( one , "/Subtype" ) ) ) ) return null;
      const pictures = new Set();
      if ( pdf.raw( ref , "/Contents" ) === null ) return pictures;
      try {
        const data = WmDocument.prototype.pageData.call( { pdf } , index );
        return data !== null && this.blank( pdf , data , pdf.inherited( ref , "/Resources" ) , options.scans ? pictures : null , 0 ) ? pictures : null;
      } catch ( error ) {
        return null;
      }
    } );
    hooks.progress( 0.4 , "" );
    const empty = new Set();
    const wanted = Array.from( new Set( waiting.flatMap( ( pictures ) => pictures ? Array.from( pictures ) : [] ) ) );
    await LocalDrawing.streams( qpdf , source , pdf , wanted , "all" , ( ref , data , dict ) => {
      if ( dict[ "/Filter" ] == null && this.empty( data , pdf.get( ref , "/BitsPerComponent" ) ) ) empty.add( ref );
    } );
    hooks.progress( 0.8 , "" );
    const kept = waiting.flatMap( ( pictures , index ) => pictures && Array.from( pictures ).every( ( ref ) => empty.has( ref ) ) ? [] : [ index ] );
    if ( !kept.length ) throw new Error( "all_blank" );
    if ( kept.length === pageCount ) return { pages: await LocalDrawing.save( qpdf , pdf , source , work , hooks , sourceName , "no blank pages" ) , removed: 0 };
    const target = work + "/" + ( hooks.prefix || "" ) + "kept.pdf";
    await LocalCut.cut( qpdf , source , kept , target , true );
    return { pages: await LocalDrawing.handOver( target , hooks , kept.length , sourceName , "no blank pages" ) , removed: pageCount - kept.length };
  },
};

if ( typeof module !== "undefined" && module.exports ) module.exports = { LocalRemoveBlank };
