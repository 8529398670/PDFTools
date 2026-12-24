// Reading a page's text in the order it is painted, in the browser: a port
// of app/actions/text.py, on qpdf's JSON (wm_core.js). See there for how
// words and lines are told apart.
const LocalText = {
  SPACE_GAP: 0.1,
  LETTER_GAP: 0.2,
  LINE_GAP: 0.5,
  BLANK_GAP: 2,
  USUAL_WIDTH: 500,
  MAX_DEPTH: 12,
  WIDTHS: {
    "Helvetica": "278 278 355 556 556 889 667 221 333 333 389 584 278 333 278 278 556 556 556 556 556 556 556 556 556 556 278 278 584 584 584 556 1015 667 667 722 722 667 611 778 722 278 500 667 556 833 722 778 667 778 722 667 611 722 667 944 667 667 611 278 278 278 469 556 222 556 556 500 556 556 278 556 556 222 222 500 222 833 556 556 556 556 333 500 278 556 500 722 500 500 500 334 260 334 584",
    "Helvetica-Bold": "278 333 474 556 556 889 722 278 333 333 389 584 278 333 278 278 556 556 556 556 556 556 556 556 556 556 333 333 584 584 584 611 975 722 722 722 722 667 611 778 722 278 556 722 611 833 722 778 667 778 722 667 611 722 667 944 667 667 611 333 278 333 584 556 278 556 611 556 611 556 333 611 611 278 278 556 278 889 611 611 611 611 389 556 333 611 556 778 556 556 500 389 280 389 584",
    "Times": "250 333 408 500 500 833 778 333 333 333 500 564 250 333 250 278 500 500 500 500 500 500 500 500 500 500 278 278 564 564 564 444 921 722 667 667 722 611 556 722 722 333 389 722 611 889 722 722 556 722 667 556 611 722 722 944 722 722 611 333 278 333 469 500 333 444 500 444 500 444 333 500 500 278 278 500 278 778 500 500 500 500 333 389 278 500 500 722 500 500 444 480 200 480 541",
    "Times-Bold": "250 333 555 500 500 1000 833 333 333 333 500 570 250 333 250 278 500 500 500 500 500 500 500 500 500 500 333 333 570 570 570 500 930 722 667 722 722 667 611 778 778 389 500 778 667 944 722 778 611 778 722 556 667 722 722 1000 722 722 667 333 278 333 581 500 333 500 556 444 556 444 333 500 556 278 333 556 278 833 556 500 556 556 444 389 333 556 500 722 500 500 444 394 220 394 520",
    "Times-Italic": "250 333 420 500 500 833 778 333 333 333 500 675 250 333 250 278 500 500 500 500 500 500 500 500 500 500 333 333 675 675 675 500 920 611 611 667 722 611 611 722 722 333 444 667 556 833 667 722 611 722 611 500 556 722 611 833 611 556 556 389 278 389 422 500 333 500 500 444 500 444 278 500 500 278 278 444 278 722 500 500 500 500 389 389 278 500 444 667 444 444 389 400 275 400 541",
    "Times-BoldItalic": "250 389 555 500 500 833 778 333 333 333 500 570 250 333 250 278 500 500 500 500 500 500 500 500 500 500 333 333 570 570 570 500 832 667 667 667 722 667 667 722 778 389 500 667 611 889 722 722 611 722 667 556 611 722 667 889 667 611 611 333 278 333 570 500 333 500 500 444 500 444 333 500 556 278 278 500 278 778 556 500 500 500 389 389 278 556 444 667 500 444 389 348 220 348 570",
  },
  CODES: { 39: "quoteright" , 96: "quoteleft" , 169: "quotesingle" , 170: "quotedblleft" , 174: "fi" , 175: "fl" , 177: "endash" ,
    183: "bullet" , 185: "quoteright" , 186: "quotedblright" , 208: "emdash" , 245: "dotlessi" , 251: "germandbls" },

  // The PDF with its text's streams read: page contents, forms, ToUnicode
  // maps, and the Type 1 programs of fonts that name no encoding.
  load( qpdf , source ) {
    return LocalWatermarks.load( qpdf , source , ( pdf ) => {
      const programs = [];
      for ( const entry of Object.values( pdf.objects ) ) {
        const dict = entry.value;
        if ( !dict || typeof dict !== "object" || dict[ "/Type" ] !== "/Font" || dict[ "/Encoding" ] != null || dict[ "/ToUnicode" ] != null ) continue;
        const program = pdf.raw( dict[ "/FontDescriptor" ] , "/FontFile" );
        if ( program ) programs.push( program );
      }
      return programs;
    } );
  },

  standardName( base ) {
    const name = base.replace( /^\/+/ , "" ).split( "+" ).pop().replace( /,/g , "-" );
    const bold = name.includes( "Bold" );
    const slanted = name.includes( "Italic" ) || name.includes( "Oblique" );
    if ( name.startsWith( "Courier" ) ) return "Courier";
    if ( name.startsWith( "Helvetica" ) || name.startsWith( "Arial" ) ) return bold ? "Helvetica-Bold" : "Helvetica";
    if ( name.startsWith( "Times" ) ) return "Times" + ( bold || slanted ? "-" : "" ) + ( bold ? "Bold" : "" ) + ( slanted ? "Italic" : "" );
    return "";
  },

  fillIn( pdf , info , font ) {
    if ( ![ "/Type1" , "/TrueType" , "/MMType1" ].includes( pdf.get( font , "/Subtype" ) ) ) return;
    const standard = this.standardName( String( pdf.get( font , "/BaseFont" ) || "" ) );
    if ( pdf.get( font , "/Encoding" ) === null && !info.toUnicode.size ) {
      const program = pdf.raw( pdf.get( font , "/FontDescriptor" ) , "/FontFile" );
      if ( program && pdf.isStream( program ) ) {
        const head = new TextDecoder( "latin1" ).decode( pdf.data( program ) || new Uint8Array( 0 ) ).split( "eexec" )[ 0 ];
        for ( const match of head.matchAll( /dup[ \t\r\n]+(\d{1,3})[ \t\r\n]*\/([^ \t\r\n/]+)[ \t\r\n]+put/g ) ) info.differences.set( Number( match[ 1 ] ) , match[ 2 ] );
      } else if ( standard ) {
        Object.entries( this.CODES ).forEach( ( [ code , name ] ) => info.differences.set( Number( code ) , name ) );
      }
    }
    if ( !info.widths.size && standard === "Courier" ) info.defaultWidth = 600;
    else if ( !info.widths.size && standard ) this.WIDTHS[ standard ].split( " " ).forEach( ( width , at ) => info.widths.set( 32 + at , Number( width ) ) );
  },

  // pages( pdf ) answers a function from a page's index to its text.
  reader( pdf ) {
    const fonts = new Map();
    const plain = ( name ) => ( { name , bytesPerCode: 1 , toUnicode: new Map() , differences: new Map() , baseIsAscii: true , widths: new Map() , defaultWidth: null } );
    const fontOf = ( resources , name ) => {
      const ref = pdf.raw( pdf.get( resources , "/Font" ) , name );
      if ( ref === null || pdf.resolve( ref ) === null ) return plain( name );
      const keyed = WmPdf.isRef( ref );
      if ( keyed && fonts.has( ref ) ) return fonts.get( ref );
      let font;
      try {
        font = WmText.font( pdf , name , ref );
        this.fillIn( pdf , font , ref );
      } catch ( error ) {
        font = plain( name );
      }
      if ( keyed ) fonts.set( ref , font );
      return font;
    };
    const pageData = ( index ) => WmDocument.prototype.pageData.call( { pdf } , index );
    return ( index ) => {
      const parts = [];
      const data = pageData( index );
      if ( data !== null ) this.read( pdf , data , pdf.get( pdf.pageRefs[ index ] , "/Resources" ) , WM_IDENTITY , this.writer( parts ) , 0 , fontOf );
      return parts.join( "" ).split( "\n" ).map( ( line ) => line.replace( /^ +| +$/g , "" ) ).join( "\n" ).replace( /^\n+|\n+$/g , "" );
    };
  },

  // text._Writer: add( text , start , end , size ).
  writer( parts ) {
    let pen = null;
    return ( text , start , end , size ) => {
      if ( !text ) return;
      if ( pen ) {
        const [ x , y , ux , uy , before ] = pen;
        const dx = start[ 0 ] - x;
        const dy = start[ 1 ] - y;
        const along = dx * ux + dy * uy;
        const across = Math.abs( dx * uy - dy * ux );
        const em = Math.max( size , before , 0.001 );
        if ( across > this.LINE_GAP * em ) parts.push( across > this.BLANK_GAP * em ? "\n\n" : "\n" );
        else if ( ( along > this.SPACE_GAP * em || along < -em ) && !/[ \n]$/.test( parts[ parts.length - 1 ] ) && !text.startsWith( " " ) ) parts.push( " " );
      }
      parts.push( text );
      const length = Math.hypot( end[ 0 ] - start[ 0 ] , end[ 1 ] - start[ 1 ] );
      pen = length > 0
        ? [ end[ 0 ] , end[ 1 ] , ( end[ 0 ] - start[ 0 ] ) / length , ( end[ 1 ] - start[ 1 ] ) / length , size ]
        : [ end[ 0 ] , end[ 1 ] , 1 , 0 , size ];
    };
  },

  numbers( operands , count ) {
    const wanted = operands.slice( 0 , count );
    return wanted.length === count && wanted.every( ( one ) => one.k === "n" ) ? wanted.map( ( one ) => one.v ) : null;
  },

  read( pdf , data , resources , ctm , write , depth , fontOf ) {
    let instructions;
    try { instructions = WmContent.parse( data ); } catch ( error ) { return; }
    const mul = WmMatrix.mul;
    const stack = [];
    let font = { name: "?" , bytesPerCode: 1 , toUnicode: new Map() , differences: new Map() , baseIsAscii: true , widths: new Map() , defaultWidth: null };
    let [ size , spacing , wordSpacing , leading , rise , stretch ] = [ 0 , 0 , 0 , 0 , 0 , 1 ];
    let line = WM_IDENTITY;
    let pen = WM_IDENTITY;

    const show = ( raw ) => {
      const step = font.bytesPerCode;
      const chars = [];
      let across = 0;
      for ( let at = 0 ; at + step <= raw.length ; at += step ) {
        const code = WmText.big( raw.subarray( at , at + step ) );
        const width = WmText.width( font , code );
        across += ( ( width === null || width === undefined ? this.USUAL_WIDTH : width ) / 1000 * size + spacing + ( step === 1 && code === 32 ? wordSpacing : 0 ) ) * stretch;
        chars.push( WmText.char( font , code ) );
      }
      if ( !chars.length ) return;
      const place = mul( [ 1 , 0 , 0 , 1 , 0 , rise ] , mul( pen , ctm ) );
      pen = mul( [ 1 , 0 , 0 , 1 , across , 0 ] , pen );
      const after = mul( [ 1 , 0 , 0 , 1 , 0 , rise ] , mul( pen , ctm ) );
      const apart = size && spacing > this.LETTER_GAP * Math.abs( size ) ? " " : "";
      const text = Array.from( chars.filter( ( char ) => char !== WmText.UNKNOWN ).join( apart ) )
        .map( ( char ) => WmPy.isspace( char ) ? " " : WmPy.UNPRINTABLE.test( char ) ? "" : char ).join( "" );
      write( text , [ place[ 4 ] , place[ 5 ] ] , [ after[ 4 ] , after[ 5 ] ] , Math.abs( size ) * Math.hypot( place[ 2 ] , place[ 3 ] ) );
    };
    const nextLine = ( x , y ) => { line = pen = mul( [ 1 , 0 , 0 , 1 , x , y ] , line ); };

    for ( const { op , operands } of instructions ) {
      let values;
      if ( op === "q" ) stack.push( [ ctm , font , size , spacing , wordSpacing , leading , rise , stretch ] );
      else if ( op === "Q" ) {
        if ( stack.length ) [ ctm , font , size , spacing , wordSpacing , leading , rise , stretch ] = stack.pop();
      } else if ( op === "cm" ) {
        if ( ( values = this.numbers( operands , 6 ) ) ) ctm = mul( values , ctm );
      } else if ( op === "BT" ) line = pen = WM_IDENTITY;
      else if ( op === "Tf" && operands.length >= 2 ) {
        font = fontOf( resources , String( operands[ 0 ].v ) );
        size = ( this.numbers( operands.slice( 1 ) , 1 ) || [ size ] )[ 0 ];
      } else if ( [ "Tc" , "Tw" , "TL" , "Ts" , "Tz" ].includes( op ) ) {
        if ( !( values = this.numbers( operands , 1 ) ) ) continue;
        if ( op === "Tc" ) spacing = values[ 0 ];
        else if ( op === "Tw" ) wordSpacing = values[ 0 ];
        else if ( op === "TL" ) leading = values[ 0 ];
        else if ( op === "Ts" ) rise = values[ 0 ];
        else stretch = values[ 0 ] / 100;
      } else if ( op === "Td" || op === "TD" ) {
        if ( !( values = this.numbers( operands , 2 ) ) ) continue;
        if ( op === "TD" ) leading = -values[ 1 ];
        nextLine( values[ 0 ] , values[ 1 ] );
      } else if ( op === "Tm" ) {
        if ( ( values = this.numbers( operands , 6 ) ) ) line = pen = values;
      } else if ( op === "T*" ) nextLine( 0 , -leading );
      else if ( op === "Tj" || op === "'" || op === '"' ) {
        if ( op === '"' && ( values = this.numbers( operands , 2 ) ) ) [ wordSpacing , spacing ] = values;
        if ( op !== "Tj" ) nextLine( 0 , -leading );
        const last = operands[ operands.length - 1 ];
        if ( last && last.k === "str" ) show( last.v );
      } else if ( op === "TJ" && operands.length && operands[ 0 ].k === "arr" ) {
        for ( const item of operands[ 0 ].v ) {
          if ( item.k === "str" ) show( item.v );
          else if ( item.k === "n" ) pen = mul( [ 1 , 0 , 0 , 1 , -item.v / 1000 * size * stretch , 0 ] , pen );
        }
      } else if ( op === "Do" && operands.length && depth < this.MAX_DEPTH ) {
        const ref = pdf.raw( pdf.get( resources , "/XObject" ) , String( operands[ 0 ].v ) );
        if ( ref === null || !pdf.isStream( ref ) || pdf.get( ref , "/Subtype" ) !== "/Form" ) continue;
        const inside = pdf.data( ref );
        if ( inside === null ) continue;
        const matrix = ( pdf.get( ref , "/Matrix" ) || [] ).slice( 0 , 6 ).map( ( one ) => pdf.resolve( one ) );
        const inner = matrix.length === 6 && matrix.every( ( one ) => typeof one === "number" ) ? mul( matrix , ctm ) : ctm;
        const own = pdf.get( ref , "/Resources" );
        this.read( pdf , inside , own === null ? resources : own , inner , write , depth + 1 , fontOf );
      }
    }
  },
};

if ( typeof module !== "undefined" && module.exports ) module.exports = { LocalText };
