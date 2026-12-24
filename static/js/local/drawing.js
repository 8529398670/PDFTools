// What the tools that change pages in place share, in the browser:
// app/actions/drawing.py on qpdf's JSON (WmPdf, wm_core.js).
const LocalDrawing = {
  MM: 72 / 25.4,
  PAPER: { a3: [ 841.89 , 1190.551 ] , a4: [ 595.276 , 841.89 ] , a5: [ 419.528 , 595.276 ] , letter: [ 612 , 792 ] , legal: [ 612 , 1008 ] },
  OTHER_WIDTH: 556,
  // The most bytes of streams read at a time.
  BATCH_BYTES: 64 * 1024 * 1024,
  // Windows-1252's codes 128 to 159, a space for the five it leaves out.
  HIGH: "\u20ac \u201a\u0192\u201e\u2026\u2020\u2021\u02c6\u2030\u0160\u2039\u0152 \u017d  \u2018\u2019\u201c\u201d\u2022\u2013\u2014\u02dc\u2122\u0161\u203a\u0153 \u017e\u0178",
  cp1252: null,

  // The PDF's objects, without its streams' data.
  open( qpdf , source ) {
    return new WmPdf( qpdf.json( [ "--json=2" , "--json-key=pages" , "--json-key=qpdf" , "--json-stream-data=none" , source ] ) );
  },

  root( pdf ) { return pdf.resolve( pdf.objects.trailer.value[ "/Root" ] ); },
  isDict( value ) { return value !== null && typeof value === "object" && !Array.isArray( value ); },
  list( pdf , value ) { const found = pdf.resolve( value ); return Array.isArray( found ) ? found : []; },
  numbersOf( pdf , value ) { return this.list( pdf , value ).map( ( one ) => pdf.resolve( one ) ); },

  ownEverything( pdf , ref ) {
    const page = pdf.resolve( ref );
    for ( const key of [ "/Resources" , "/MediaBox" , "/CropBox" , "/Rotate" ] ) {
      if ( page[ key ] !== undefined ) continue;
      const value = pdf.inherited( ref , key );
      if ( value !== null ) page[ key ] = value;
    }
    pdf.touch( ref );
  },

  boxOf( pdf , ref ) {
    const box = ( pdf.inherited( ref , "/CropBox" ) || pdf.inherited( ref , "/MediaBox" ) ).map( ( one ) => pdf.resolve( one ) );
    return [ Math.min( box[ 0 ] , box[ 2 ] ) , Math.min( box[ 1 ] , box[ 3 ] ) , Math.max( box[ 0 ] , box[ 2 ] ) , Math.max( box[ 1 ] , box[ 3 ] ) ];
  },

  turnOf( pdf , ref ) { return ( ( Math.floor( ( pdf.inherited( ref , "/Rotate" ) || 0 ) / 90 ) % 4 ) + 4 ) % 4; },

  seenSize( pdf , ref ) {
    const [ x0 , y0 , x1 , y1 ] = this.boxOf( pdf , ref );
    return this.turnOf( pdf , ref ) % 2 ? [ y1 - y0 , x1 - x0 ] : [ x1 - x0 , y1 - y0 ];
  },

  fromSeen( pdf , ref ) {
    const [ x0 , y0 , x1 , y1 ] = this.boxOf( pdf , ref );
    return [ [ 1 , 0 , 0 , 1 , x0 , y0 ] , [ 0 , 1 , -1 , 0 , x1 , y0 ] , [ -1 , 0 , 0 , -1 , x1 , y1 ] , [ 0 , -1 , 1 , 0 , x0 , y1 ] ][ this.turnOf( pdf , ref ) ];
  },

  toSeen( pdf , ref ) {
    const [ x0 , y0 , x1 , y1 ] = this.boxOf( pdf , ref );
    return [ [ 1 , 0 , 0 , 1 , -x0 , -y0 ] , [ 0 , -1 , 1 , 0 , -y0 , x1 ] , [ -1 , 0 , 0 , -1 , x1 , y1 ] , [ 0 , 1 , -1 , 0 , y1 , -x0 ] ][ this.turnOf( pdf , ref ) ];
  },

  numbers( ...values ) { return values.map( ( value ) => value.toFixed( 3 ) ).join( " " ); },
  round( value ) { return Number( value.toFixed( 3 ) ); },
  hex( bytes ) { return Array.from( bytes , ( byte ) => byte.toString( 16 ).padStart( 2 , "0" ) ).join( "" ); },
  stream( pdf , text ) { return pdf.setData( null , new TextEncoder().encode( text ) ); },

  // A new stream with a dictionary of its own.
  streamWith( pdf , bytes , dict ) {
    const ref = pdf.setData( null , bytes );
    Object.assign( pdf.resolve( ref ) , dict );
    return ref;
  },

  partsOf( pdf , ref ) {
    const contents = pdf.resolve( ref )[ "/Contents" ];
    if ( contents == null ) return [];
    const found = pdf.resolve( contents );
    return Array.isArray( found ) ? found : [ contents ];
  },

  wrap( pdf , ref , before , after ) {
    pdf.resolve( ref )[ "/Contents" ] = [ this.stream( pdf , before + "\nq\n" ) , ...this.partsOf( pdf , ref ) , this.stream( pdf , "\nQ\n" + after ) ];
    pdf.touch( ref );
  },

  addResource( pdf , ref , kind , name , value ) {
    const resources = Object.assign( {} , pdf.inherited( ref , "/Resources" ) || {} );
    const group = Object.assign( {} , pdf.resolve( resources[ kind ] ) || {} );
    let number = 0;
    while ( group[ "/" + name + number ] !== undefined ) number += 1;
    group[ "/" + name + number ] = value;
    resources[ kind ] = group;
    pdf.resolve( ref )[ "/Resources" ] = resources;
    pdf.touch( ref );
    return "/" + name + number;
  },

  encode( text ) {
    if ( !this.cp1252 ) {
      this.cp1252 = new Map();
      for ( let code = 0 ; code < 256 ; code++ ) if ( code < 128 || code > 159 ) this.cp1252.set( String.fromCharCode( code ) , code );
      Array.from( this.HIGH ).forEach( ( letter , at ) => { if ( letter !== " " ) this.cp1252.set( letter , 128 + at ); } );
    }
    return Uint8Array.from( Array.from( text.replace( /\s+/g , " " ).trim() , ( letter ) => {
      if ( !this.cp1252.has( letter ) ) throw new Error( "letters" );
      return this.cp1252.get( letter );
    } ) );
  },

  textWidth( bytes , font ) {
    const widths = LocalText.WIDTHS[ font ].split( " " ).map( Number );
    return bytes.reduce( ( sum , code ) => sum + ( widths[ code - 32 ] || this.OTHER_WIDTH ) , 0 ) / 1000;
  },

  standardFont( pdf , font ) {
    return pdf.add( { "/Type": "/Font" , "/Subtype": "/Type1" , "/BaseFont": "/" + font , "/Encoding": "/WinAnsiEncoding" } );
  },

  // The document's pages are refs, in this order, straight under one node.
  setPages( pdf , refs ) {
    const top = this.root( pdf )[ "/Pages" ];
    pdf.pageRefs.concat( refs ).forEach( ( ref ) => this.ownEverything( pdf , ref ) );
    refs.forEach( ( ref ) => { pdf.resolve( ref )[ "/Parent" ] = top; } );
    const node = pdf.resolve( top );
    for ( const key of Object.keys( node ) ) delete node[ key ];
    Object.assign( node , { "/Type": "/Pages" , "/Kids": refs.slice() , "/Count": refs.length } );
    pdf.touch( top );
    pdf.pageRefs = refs.slice();
  },

  async save( qpdf , pdf , source , work , hooks , sourceName , suffix ) {
    const target = work + "/" + ( hooks.prefix || "" ) + "changed.pdf";
    await qpdf.update( source , pdf.update() , target );
    return this.handOver( target , hooks , pdf.pageRefs.length , sourceName , suffix );
  },

  async handOver( target , hooks , pageCount , sourceName , suffix ) {
    const name = LocalPages.stem( sourceName ) + " - " + suffix + ".pdf";
    await hooks.output( name , target , { pages: pageCount , first_page: 1 , last_page: pageCount , title: "" } );
    hooks.progress( 1 , name );
    return pageCount;
  },

  // Reads refs' data, decoded as far as level goes, a batch at a time, and
  // awaits each( ref , bytes , dictionary as the bytes read it ) in order.
  async streams( qpdf , source , pdf , refs , level , each ) {
    const sizeOf = ( ref ) => {
      const dict = pdf.resolve( ref );
      return Math.max( pdf.get( dict , "/Length" ) || 0 , ( pdf.get( dict , "/Width" ) || 0 ) * ( pdf.get( dict , "/Height" ) || 0 ) * 3 );
    };
    for ( let at = 0 ; at < refs.length ; ) {
      const batch = [];
      let size = 0;
      while ( at < refs.length && batch.length < 200 && ( !batch.length || size + sizeOf( refs[ at ] ) <= this.BATCH_BYTES ) ) {
        size += sizeOf( refs[ at ] );
        batch.push( refs[ at++ ] );
      }
      const read = qpdf.json( [ "--json=2" , "--json-key=qpdf" , "--json-stream-data=file" , "--json-stream-prefix=/tmp/stream" , "--decode-level=" + level ,
        ...batch.map( ( ref ) => "--json-object=" + ref.replace( / R$/ , "" ).replace( " " , "," ) ) , source ] ).qpdf[ 1 ];
      const files = batch.map( ( ref ) => read[ "obj:" + ref ].stream.datafile );
      try {
        for ( let index = 0 ; index < batch.length ; index++ ) {
          const data = qpdf.module.FS.readFile( files[ index ] );
          qpdf.remove( files[ index ] );
          await each( batch[ index ] , data , read[ "obj:" + batch[ index ] ].stream.dict || {} );
        }
      } finally {
        files.forEach( ( file ) => qpdf.remove( file ) );
      }
    }
  },

  // objects.dictionaries (app/actions/objects.py): every dictionary in the
  // file, a stream's own included, by object number.
  dictionaries( pdf ) {
    const found = [];
    const inside = ( value , depth ) => {
      if ( value === null || typeof value !== "object" || depth > 100 ) return;
      if ( Array.isArray( value ) ) value.forEach( ( one ) => inside( one , depth + 1 ) );
      else {
        found.push( value );
        Object.keys( value ).sort().forEach( ( key ) => inside( value[ key ] , depth + 1 ) );
      }
    };
    Object.keys( pdf.objects ).filter( ( key ) => key.startsWith( "obj:" ) ).map( ( key ) => key.slice( 4 ) )
      .sort( ( a , b ) => parseInt( a , 10 ) - parseInt( b , 10 ) ).forEach( ( ref ) => inside( pdf.resolve( ref ) , 0 ) );
    return found;
  },
};

if ( typeof module !== "undefined" && module.exports ) module.exports = { LocalDrawing };
